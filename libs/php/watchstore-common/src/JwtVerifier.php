<?php
declare(strict_types=1);

namespace WatchStore\Common;

use Firebase\JWT\ExpiredException;
use Firebase\JWT\JWT;
use Firebase\JWT\Key;
use Psr\Log\LoggerInterface;

/**
 * Même règle que la bibliothèque Python : vérification RS256 avec la clé PUBLIQUE (ADR-013),
 * puis contrôle du rôle. Chaque refus 401/403 est journalisé.
 */
final class JwtVerifier
{
    public function __construct(private readonly string $publicKeyPem, private readonly LoggerInterface $logger,
                                private readonly string $issuer = 'watchstore-auth', private readonly string $audience = 'watchstore') {}

    public function verify(?string $authorizationHeader, string $method = '', string $path = ''): Principal
    {
        if ($authorizationHeader === null || !str_starts_with($authorizationHeader, 'Bearer ')) {
            $this->deny(401, 'missing_token', null, $method, $path);
        }
        try {
            $claims = (array) JWT::decode(substr($authorizationHeader, 7), new Key($this->publicKeyPem, 'RS256'));
        } catch (ExpiredException) {
            $this->deny(401, 'expired_token', null, $method, $path);
        } catch (\Throwable) {
            $this->deny(401, 'invalid_token', null, $method, $path);
        }
        $aud = (array) ($claims['aud'] ?? []);
        if (($claims['iss'] ?? null) !== $this->issuer || !in_array($this->audience, $aud, true) || !isset($claims['sub'], $claims['roles'])) {
            $this->deny(401, 'invalid_claims', null, $method, $path);
        }
        return new Principal((string) $claims['sub'], array_values((array) $claims['roles']), array_values((array) ($claims['scopes'] ?? [])));
    }

    /** @param list<string> $roles */
    public function requireRole(Principal $p, array $roles, ?string $scope = null, string $method = '', string $path = ''): void
    {
        if (!$p->hasAnyRole($roles)) {
            $this->deny(403, 'role_not_allowed', $p->sub, $method, $path);
        }
        if ($scope !== null && in_array('service_account', $p->roles, true) && !$p->hasScope($scope)) {
            $this->deny(403, 'scope_missing', $p->sub, $method, $path);
        }
    }

    private function deny(int $code, string $reason, ?string $sub, string $method, string $path): never
    {
        $this->logger->warning('access_denied', ['category' => 'audit', 'http_code' => $code, 'reason' => $reason, 'user_sub' => $sub, 'method' => $method, 'path' => $path]);
        throw new AccessDenied($code, $reason);
    }
}
