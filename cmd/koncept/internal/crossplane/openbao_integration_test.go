package crossplane

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"github.com/idp-concept/koncept/internal/factory"
	"gopkg.in/yaml.v3"
)

// This opt-in test runs real composition functions in Docker and renders the pinned chart.
func TestOpenBaoComposition(t *testing.T) {
	if os.Getenv("OPENBAO_COMPOSITION_TEST") != "1" {
		t.Skip("set OPENBAO_COMPOSITION_TEST=1 to run the OpenBao composition integration test")
	}
	root, err := filepath.Abs("../../../..")
	if err != nil {
		t.Fatal(err)
	}
	dir := filepath.Join(root, "crossplane_v2", "managed_resources", "openbao")
	observed := filepath.Join(t.TempDir(), "observed.yaml")
	var mocks bytes.Buffer
	for _, name := range []string{"namespace", "seal-job", "openbao"} {
		kind, api := "Object", "kubernetes.crossplane.io/v1alpha2"
		if name == "openbao" {
			kind, api = "Release", "helm.crossplane.io/v1beta1"
		}
		fmt.Fprintf(&mocks, "---\napiVersion: %s\nkind: %s\nmetadata:\n  name: mock-%s\n  annotations:\n    crossplane.io/composition-resource-name: %s\nstatus:\n  conditions:\n    - type: Ready\n      status: \"True\"\n", api, kind, name, name)
	}
	if err := os.WriteFile(observed, mocks.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	out, err := exec.Command("crossplane", "render",
		filepath.Join(dir, "xr_instance_openbao.yaml"),
		filepath.Join(dir, "x_openbao.yaml"),
		filepath.Join(root, "crossplane_v2", "functions"),
		"--observed-resources", observed).CombinedOutput()
	if err != nil {
		t.Fatalf("crossplane render: %v\n%s", err, out)
	}

	var release map[string]any
	jobs := map[string]bool{}
	decoder := yaml.NewDecoder(bytes.NewReader(out))
	for {
		var resource map[string]any
		if err := decoder.Decode(&resource); err == io.EOF {
			break
		} else if err != nil {
			t.Fatal(err)
		}
		switch resource["kind"] {
		case "Release":
			release = resource
		case "Object":
			manifest := openbaoMap(t, openbaoMap(t, openbaoMap(t, resource, "spec"), "forProvider"), "manifest")
			if manifest["kind"] != "Job" {
				continue
			}
			name := openbaoMap(t, manifest, "metadata")["name"].(string)
			podSpec := openbaoMap(t, openbaoMap(t, openbaoMap(t, manifest, "spec"), "template"), "spec")
			security := openbaoMap(t, podSpec, "securityContext")
			if security["runAsNonRoot"] != true || security["runAsUser"] != 100 {
				t.Fatalf("job %s must specify the image's numeric non-root UID: %v", name, security)
			}
			jobs[name] = true
		}
	}
	if len(jobs) != 2 || !jobs["openbao-seal-bootstrap"] {
		t.Fatalf("expected bootstrap and configuration jobs, got %v", jobs)
	}
	values := openbaoMap(t, openbaoMap(t, openbaoMap(t, release, "spec"), "forProvider"), "values")
	raft := openbaoMap(t, openbaoMap(t, openbaoMap(t, values, "server"), "ha"), "raft")
	config, ok := raft["config"].(string)
	if !ok {
		t.Fatalf("chart Raft config must be a string, got %T", raft["config"])
	}
	var serverConfig map[string]any
	if err := json.Unmarshal([]byte(config), &serverConfig); err != nil {
		t.Fatalf("Raft config is not valid JSON: %v", err)
	}
	if openbaoMap(t, openbaoMap(t, serverConfig, "storage"), "raft")["path"] != "/openbao/data" {
		t.Fatal("Raft config does not use the data volume")
	}
	data, err := yaml.Marshal(values)
	if err != nil {
		t.Fatal(err)
	}
	valuesFile := filepath.Join(t.TempDir(), "values.yaml")
	if err := os.WriteFile(valuesFile, data, 0600); err != nil {
		t.Fatal(err)
	}
	out, err = exec.Command("helm", "template", "openbao", "openbao",
		"--repo", "https://openbao.github.io/openbao-helm", "--version", "0.30.8",
		"--namespace", "openbao", "-f", valuesFile).CombinedOutput()
	if err != nil {
		t.Fatalf("helm template: %v\n%s", err, out)
	}

	platformFactory := filepath.Join(root, "projects/platform/pre_releases/manifests/dev/factory")
	rendered, err := factory.Render(platformFactory, "crossplane")
	if err != nil {
		t.Fatalf("render platform: %v", err)
	}
	var platform map[string]any
	if err := yaml.Unmarshal([]byte(rendered), &platform); err != nil {
		t.Fatal(err)
	}
	var generated map[string]any
	resources, ok := platform["managed_resources"].([]any)
	if !ok {
		t.Fatal("platform render has no managed resources")
	}
	for _, item := range resources {
		resource, ok := item.(map[string]any)
		if ok && resource["kind"] == "XOpenBaoInstance" {
			generated = resource
		}
	}
	if generated == nil || openbaoMap(t, generated, "metadata")["name"] != "openbao-smoke" {
		t.Fatal("platform render must adopt the existing openbao-smoke XR")
	}
	spec := openbaoMap(t, generated, "spec")
	if spec["environment"] != "local" || spec["namespace"] != "openbao-smoke" || spec["imageTag"] != "2.7.3" {
		t.Fatalf("unexpected local OpenBao spec: %v", spec)
	}
	trackedPath := filepath.Join(root, "projects/platform/pre_releases/manifests/dev/output/crossplane/managed_resources/xopenbaoinstance-openbao-smoke.yaml")
	trackedBytes, err := os.ReadFile(trackedPath)
	if err != nil {
		t.Fatal(err)
	}
	var tracked map[string]any
	if err := yaml.Unmarshal(trackedBytes, &tracked); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(generated, tracked) {
		t.Fatal("tracked OpenBao XR differs from platform render")
	}
}

func openbaoMap(t *testing.T, parent map[string]any, key string) map[string]any {
	t.Helper()
	value, ok := parent[key].(map[string]any)
	if !ok {
		t.Fatalf("%s: expected map, got %T", key, parent[key])
	}
	return value
}

// This opt-in test exercises the existing local instance without restarting it.
func TestOpenBaoLocalRuntime(t *testing.T) {
	if os.Getenv("OPENBAO_RUNTIME_TEST") != "1" {
		t.Skip("set OPENBAO_RUNTIME_TEST=1 to test the local OpenBao instance")
	}
	context, err := exec.Command("kubectl", "config", "current-context").Output()
	if err != nil || string(bytes.TrimSpace(context)) != "crossplane-v2" {
		t.Fatalf("runtime test requires the crossplane-v2 context: %v", err)
	}
	xrBytes, err := os.ReadFile("../../../../crossplane_v2/managed_resources/openbao/xr_instance_openbao.yaml")
	if err != nil {
		t.Fatal(err)
	}
	var invalidXR map[string]any
	if err := yaml.Unmarshal(xrBytes, &invalidXR); err != nil {
		t.Fatal(err)
	}
	openbaoMap(t, invalidXR, "metadata")["name"] = "openbao-production-validation"
	openbaoMap(t, invalidXR, "spec")["environment"] = "production"
	invalidBytes, err := yaml.Marshal(invalidXR)
	if err != nil {
		t.Fatal(err)
	}
	dryRun := exec.Command("kubectl", "create", "--dry-run=server", "-f", "-")
	dryRun.Stdin = bytes.NewReader(invalidBytes)
	dryRunOut, dryRunErr := dryRun.CombinedOutput()
	if dryRunErr == nil || !strings.Contains(string(dryRunOut), "Unsupported value") {
		t.Fatalf("production environment should be rejected: %v\n%s", dryRunErr, dryRunOut)
	}
	out, err := exec.Command("kubectl", "get", "xopenbaoinstance", "openbao-smoke",
		"-o", `jsonpath={.status.conditions[?(@.type=="Ready")].status}`).CombinedOutput()
	if err != nil || string(out) != "True" {
		t.Fatalf("OpenBao XR is not Ready: %v: %s", err, out)
	}
	out, err = exec.Command("kubectl", "exec", "-n", "openbao-smoke", "openbao-smoke-0",
		"--", "bao", "status", "-format=json").CombinedOutput()
	if err != nil {
		t.Fatalf("OpenBao status: %v\n%s", err, out)
	}
	var status struct {
		Initialized bool   `json:"initialized"`
		Sealed      bool   `json:"sealed"`
		Version     string `json:"version"`
	}
	if err := json.Unmarshal(out, &status); err != nil {
		t.Fatal(err)
	}
	if !status.Initialized || status.Sealed || status.Version != "2.7.3" {
		t.Fatalf("unexpected OpenBao status: %+v", status)
	}
	token, err := exec.Command("kubectl", "create", "token", "erp-backend-sa",
		"-n", "erp-backend", "--duration=10m").Output()
	if err != nil {
		t.Fatalf("create ERP service account token: %v", err)
	}
	cmd := exec.Command("kubectl", "exec", "-i", "-n", "openbao-smoke", "openbao-smoke-0",
		"--", "/bin/sh", "-c", `set -eu
jwt=$(cat)
export BAO_ADDR=http://127.0.0.1:8200
BAO_TOKEN=$(bao write -field=token auth/kubernetes/login role=erp-backend jwt="$jwt")
export BAO_TOKEN
ciphertext=$(bao write -force -field=ciphertext transit/datakey/plaintext/pii-kek)
bao write transit/decrypt/pii-kek ciphertext="$ciphertext" >/dev/null`)
	cmd.Stdin = bytes.NewReader(token)
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("ERP Kubernetes auth and Transit operations: %v\n%s", err, out)
	}
}
