from django.conf import settings
from django.test import SimpleTestCase

from test_lab.quickstart.settings import parse_comma_separated_origins
from test_lab.runner.opponent_keys import resolve_opponent_race_build


class CsrfProxySettingsTests(SimpleTestCase):
    """CSRF / TLS settings for HTTPS reverse-proxy deployments."""

    def test_secure_proxy_ssl_header_trusts_x_forwarded_proto(self):
        self.assertEqual(
            settings.SECURE_PROXY_SSL_HEADER,
            ('HTTP_X_FORWARDED_PROTO', 'https'),
        )

    def test_csrf_trusted_origins_defaults_to_empty_list(self):
        self.assertEqual(settings.CSRF_TRUSTED_ORIGINS, [])

    def test_allowed_hosts_defaults_allow_all(self):
        self.assertIn('*', settings.ALLOWED_HOSTS)

    def test_parse_comma_separated_origins_strips_and_skips_empty(self):
        self.assertEqual(
            parse_comma_separated_origins(
                ' https://example.com , ,https://other.example '
            ),
            ['https://example.com', 'https://other.example'],
        )

    def test_parse_comma_separated_origins_unset_or_blank(self):
        self.assertEqual(parse_comma_separated_origins(None), [])
        self.assertEqual(parse_comma_separated_origins(''), [])
        self.assertEqual(parse_comma_separated_origins('  ,  , '), [])


class OpponentRaceBuildLookupTests(SimpleTestCase):
    """Blizzard AI race/build keys must match lowercase runner dicts."""

    def test_protoss_macro_resolves_to_lowercase_keys(self):
        race, build = resolve_opponent_race_build('Protoss', 'Macro')
        self.assertEqual(race, 'protoss')
        self.assertEqual(build, 'macro')
