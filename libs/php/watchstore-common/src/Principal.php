<?php
declare(strict_types=1);

namespace WatchStore\Common;

/** Identité extraite d'un JWT vérifié (claims sub, roles, scopes). */
final class Principal
{
    /** @param list<string> $roles @param list<string> $scopes */
    public function __construct(public readonly string $sub, public readonly array $roles, public readonly array $scopes = []) {}

    /** @param list<string> $allowed */
    public function hasAnyRole(array $allowed): bool
    {
        return array_intersect($this->roles, $allowed) !== [];
    }

    public function hasScope(string $scope): bool
    {
        return in_array($scope, $this->scopes, true);
    }
}
