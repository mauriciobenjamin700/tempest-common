"""OAuth2 / OIDC clients for third-party login, with no web framework.

* :class:`GoogleOAuthClient` -- Google identity, with its fixed endpoints.
* :class:`GitHubOAuthClient` -- GitHub OAuth (not OIDC: the identity comes
  from ``GET /user``, and the verified address from ``GET /user/emails``).
* :class:`OIDCProvider` -- any conformant IdP (Auth0, Keycloak, Okta,
  Microsoft Entra, Cognito), given its endpoints. Pass it an
  :class:`OIDCTokenVerifier` to check realm-signed tokens offline instead of
  asking the IdP.
* :class:`OIDCTokenVerifier` -- verify a realm's signed access token against
  its cached JWK Set.

The clients **only** cover the OAuth2 dance: the authorize URL, the code
exchange, the user, and whether a presented token was issued to this
application. Storing the user, minting a session token and setting a cookie
belong to the service.

Only :class:`OIDCTokenVerifier` needs the ``[oauth]`` extra (PyJWT with
``cryptography``), and it raises :class:`ImportError` on instantiation
without it. Refusals go through :func:`tempest_common.errors.make_error`.

Copied from ``tempest_fastapi_sdk.api.oauth`` and
``tempest_fastapi_sdk.api.oidc_verifier`` (1.9.0) with the same public
names; the errors trade the ``Exception`` suffix for ``Error``.
"""

from tempest_common.security.oauth.base import (
    OAuthAudienceVerifier as OAuthAudienceVerifier,
)
from tempest_common.security.oauth.base import OAuthClient as OAuthClient
from tempest_common.security.oauth.base import OAuthTokens as OAuthTokens
from tempest_common.security.oauth.base import OAuthUser as OAuthUser
from tempest_common.security.oauth.base import (
    generate_oauth_state as generate_oauth_state,
)
from tempest_common.security.oauth.clients import (
    GitHubOAuthClient as GitHubOAuthClient,
)
from tempest_common.security.oauth.clients import (
    GoogleOAuthClient as GoogleOAuthClient,
)
from tempest_common.security.oauth.errors import (
    OAuthAudienceUnverifiableError as OAuthAudienceUnverifiableError,
)
from tempest_common.security.oauth.errors import OAuthError as OAuthError
from tempest_common.security.oauth.errors import (
    OAuthProviderUnavailableError as OAuthProviderUnavailableError,
)
from tempest_common.security.oauth.errors import (
    OAuthTokenAudienceMismatchError as OAuthTokenAudienceMismatchError,
)
from tempest_common.security.oauth.errors import (
    OAuthTokenRejectedError as OAuthTokenRejectedError,
)
from tempest_common.security.oauth.oidc import OIDCProvider as OIDCProvider
from tempest_common.security.oauth.verifier import (
    ALWAYS_REQUIRED_CLAIMS as ALWAYS_REQUIRED_CLAIMS,
)
from tempest_common.security.oauth.verifier import (
    OIDCTokenVerifier as OIDCTokenVerifier,
)

__all__: list[str] = [
    "ALWAYS_REQUIRED_CLAIMS",
    "GitHubOAuthClient",
    "GoogleOAuthClient",
    "OAuthAudienceUnverifiableError",
    "OAuthAudienceVerifier",
    "OAuthClient",
    "OAuthError",
    "OAuthProviderUnavailableError",
    "OAuthTokenAudienceMismatchError",
    "OAuthTokenRejectedError",
    "OAuthTokens",
    "OAuthUser",
    "OIDCProvider",
    "OIDCTokenVerifier",
    "generate_oauth_state",
]
