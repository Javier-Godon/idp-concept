#!/usr/bin/env python3
"""Operator security settings of the ERP realm (idempotent; Keycloak 26 admin REST API).

MFA for platform operators (owner console Q-KC-2):
  * browser flow `browser-operator-mfa` (copy of the built-in `browser` flow, which stays untouched):
      forms
        Username Password Form              REQUIRED   (amr "pwd", max age 10 h)
        Operator MFA                        CONDITIONAL
          Condition - user role platform_admin  REQUIRED
          OTP Form                          REQUIRED   (amr "otp", max age 10 h; no OTP yet -> Configure OTP)
        Browser - Conditional 2FA           CONDITIONAL (existing optional 2FA, now skipped for operators)
          Condition - user role platform_admin, negated
  * the realm's browser flow is set to it;
  * the owner console clients emit the `amr` claim, which their BFF requires (fail closed).

private_key_jwt for the deployed BFF clients (Q-KC-3), with --private-key-jwt CLIENT_ID=JWKS_URL:
  client authenticator "Signed JWT" (`client-jwt`, ES256) with the BFF's public keys read from its JWKS URL.
  The client secret is no longer accepted for that client.

Environment: KEYCLOAK_URL (e.g. https://bluesolution.es/iam), KEYCLOAK_REALM (default railway),
KEYCLOAK_ADMIN_USERNAME / KEYCLOAK_ADMIN_PASSWORD (master realm, admin-cli), KEYCLOAK_INSECURE_TLS=1 for a
self-signed dev certificate. Never pass credentials as arguments.

Usage:
  erp_keycloak_operator_security.py [--operator-mfa] [--private-key-jwt CLIENT_ID=JWKS_URL ...]
"""
import argparse
import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

FLOW = 'browser-operator-mfa'
OPERATOR_SUBFLOW = 'Operator MFA'
OPERATOR_ROLE = 'platform_admin'
OWNER_CLIENTS = ('erp-owner-admin-bff', 'erp-owner-admin-bff-dev')
# Keycloak puts an execution's reference value in `amr` only while the authentication is younger than its
# max age. Unset, `otp` disappears from tokens issued later (code exchange, every refresh): use the SSO maximum.
AMR_MAX_AGE_SECONDS = '36000'


def amr_reference(value):
    return {'default.reference.value': value, 'default.reference.maxAge': AMR_MAX_AGE_SECONDS}


class Keycloak:
    def __init__(self):
        self.base = os.environ['KEYCLOAK_URL'].rstrip('/')
        self.realm = os.environ.get('KEYCLOAK_REALM', 'railway')
        self.ctx = ssl.create_default_context()
        if os.environ.get('KEYCLOAK_INSECURE_TLS') == '1':
            self.ctx.check_hostname = False
            self.ctx.verify_mode = ssl.CERT_NONE
        token = self._call('POST', f'{self.base}/realms/master/protocol/openid-connect/token', form={
            'grant_type': 'password', 'client_id': 'admin-cli',
            'username': os.environ['KEYCLOAK_ADMIN_USERNAME'], 'password': os.environ['KEYCLOAK_ADMIN_PASSWORD'],
        })
        self.token = token['access_token']

    def _call(self, method, url, body=None, form=None):
        data, headers = None, {}
        if form is not None:
            data, headers['Content-Type'] = urllib.parse.urlencode(form).encode(), 'application/x-www-form-urlencoded'
        elif body is not None:
            data, headers['Content-Type'] = json.dumps(body).encode(), 'application/json'
        if getattr(self, 'token', None):
            headers['Authorization'] = f'Bearer {self.token}'
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, context=self.ctx) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            sys.exit(f'{method} {url.split("/admin/realms/")[-1]} -> {error.code} {error.read().decode()[:300]}')

    def admin(self, method, path, body=None):
        return self._call(method, f'{self.base}/admin/realms/{self.realm}{path}', body)


def q(alias):
    return urllib.parse.quote(alias, safe='')


def executions(kc):
    return kc.admin('GET', f'/authentication/flows/{q(FLOW)}/executions')


def find(kc, predicate):
    return next((e for e in executions(kc) if predicate(e)), None)


def set_requirement(kc, execution, requirement):
    if execution['requirement'] != requirement:
        kc.admin('PUT', f'/authentication/flows/{q(FLOW)}/executions', {**execution, 'requirement': requirement})


def ensure_config(kc, execution, alias, config):
    if execution.get('authenticationConfig'):
        current = kc.admin('GET', f'/authentication/config/{execution["authenticationConfig"]}')
        if current.get('config') != config:
            kc.admin('PUT', f'/authentication/config/{current["id"]}', {**current, 'config': config})
    else:
        kc.admin('POST', f'/authentication/executions/{execution["id"]}/config', {'alias': alias, 'config': config})


def child(kc, parent, predicate):
    """Direct child of the sub-flow `parent` (executions are listed depth-first with a level and an index)."""
    items = executions(kc)
    start = next(i for i, e in enumerate(items) if e['id'] == parent['id'])
    for e in items[start + 1:]:
        if e['level'] <= parent['level']:
            return None
        if e['level'] == parent['level'] + 1 and predicate(e):
            return e
    return None


def add_execution(kc, parent, provider):
    kc.admin('POST', f'/authentication/flows/{q(parent["displayName"])}/executions/execution', {'provider': provider})
    return child(kc, parent, lambda e: e.get('providerId') == provider and not e.get('authenticationConfig')) \
        or child(kc, parent, lambda e: e.get('providerId') == provider)


def role_condition(kc, parent, negate, alias):
    condition = child(kc, parent, lambda e: e.get('providerId') == 'conditional-user-role') \
        or add_execution(kc, parent, 'conditional-user-role')
    set_requirement(kc, condition, 'REQUIRED')
    ensure_config(kc, condition, alias, {'condUserRole': OPERATOR_ROLE, 'negate': 'true' if negate else 'false'})


def operator_mfa(kc):
    flows = kc.admin('GET', '/authentication/flows')
    if not any(f['alias'] == FLOW for f in flows):
        kc.admin('POST', '/authentication/flows/browser/copy', {'newName': FLOW})
        print(f'created flow {FLOW}')

    forms = find(kc, lambda e: e['level'] == 0 and e.get('authenticationFlow') and e['displayName'].endswith('forms'))
    password = child(kc, forms, lambda e: e.get('providerId') == 'auth-username-password-form')
    ensure_config(kc, password, f'{FLOW}-pwd', amr_reference('pwd'))

    operator = child(kc, forms, lambda e: e['displayName'] == OPERATOR_SUBFLOW)
    if not operator:
        kc.admin('POST', f'/authentication/flows/{q(forms["displayName"])}/executions/flow', {
            'alias': OPERATOR_SUBFLOW, 'type': 'basic-flow', 'provider': 'registration-page-form',
            'description': 'Platform operators (platform_admin) always pass a second factor',
        })
        operator = child(kc, forms, lambda e: e['displayName'] == OPERATOR_SUBFLOW)
        print(f'created sub-flow {OPERATOR_SUBFLOW}')
    set_requirement(kc, operator, 'CONDITIONAL')
    role_condition(kc, operator, negate=False, alias=f'{FLOW}-operator')
    otp = child(kc, operator, lambda e: e.get('providerId') == 'auth-otp-form') or add_execution(kc, operator, 'auth-otp-form')
    set_requirement(kc, otp, 'REQUIRED')
    ensure_config(kc, otp, f'{FLOW}-otp', amr_reference('otp'))

    optional_2fa = child(kc, forms, lambda e: e.get('authenticationFlow') and e['displayName'].endswith('Conditional 2FA'))
    role_condition(kc, optional_2fa, negate=True, alias=f'{FLOW}-not-operator')
    optional_otp = child(kc, optional_2fa, lambda e: e.get('providerId') == 'auth-otp-form')
    if optional_otp:
        ensure_config(kc, optional_otp, f'{FLOW}-optional-otp', amr_reference('otp'))

    realm = kc.admin('GET', '')
    if realm['browserFlow'] != FLOW:
        kc.admin('PUT', '', {'browserFlow': FLOW})
        print(f'realm browser flow -> {FLOW}')

    for client_id in OWNER_CLIENTS:
        for c in kc.admin('GET', f'/clients?clientId={q(client_id)}'):
            mappers = kc.admin('GET', f'/clients/{c["id"]}/protocol-mappers/models')
            if not any(m['protocolMapper'] == 'oidc-amr-mapper' for m in mappers):
                kc.admin('POST', f'/clients/{c["id"]}/protocol-mappers/models', {
                    'name': 'amr', 'protocol': 'openid-connect', 'protocolMapper': 'oidc-amr-mapper',
                    'config': {'id.token.claim': 'true', 'access.token.claim': 'true', 'introspection.token.claim': 'true'},
                })
                print(f'{client_id}: amr mapper added')
    print('operator MFA: ok')


def private_key_jwt(kc, client_id, jwks_url):
    matches = kc.admin('GET', f'/clients?clientId={q(client_id)}')
    if not matches:
        sys.exit(f'client {client_id} not found')
    c = matches[0]
    wanted = {'use.jwks.url': 'true', 'jwks.url': jwks_url, 'use.jwks.string': 'false',
              'token.endpoint.auth.signing.alg': 'ES256'}
    attributes = {**c.get('attributes', {}), **wanted}
    if c.get('clientAuthenticatorType') != 'client-jwt' or attributes != c.get('attributes', {}):
        kc.admin('PUT', f'/clients/{c["id"]}', {**c, 'clientAuthenticatorType': 'client-jwt', 'attributes': attributes})
        print(f'{client_id}: private_key_jwt ({jwks_url})')
    print(f'{client_id}: private_key_jwt ok')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--operator-mfa', action='store_true')
    parser.add_argument('--private-key-jwt', action='append', default=[], metavar='CLIENT_ID=JWKS_URL')
    args = parser.parse_args()
    if not args.operator_mfa and not args.private_key_jwt:
        parser.error('nothing to do')
    kc = Keycloak()
    if args.operator_mfa:
        operator_mfa(kc)
    for item in args.private_key_jwt:
        client_id, _, jwks_url = item.partition('=')
        private_key_jwt(kc, client_id, jwks_url)


if __name__ == '__main__':
    main()
