<?php
declare(strict_types=1);

namespace App\GraphQL;

use GraphQL\Error\ProvidesExtensions;
use GraphQL\Error\UserError;

/**
 * Erreur métier montrée au client avec un code stable (extensions.code).
 * UserError seul n'accepte pas d'extensions : graphql-php les lit via ProvidesExtensions.
 */
final class ClientError extends UserError implements ProvidesExtensions
{
    /** @param array<string, mixed> $extensions */
    public function __construct(string $message, private readonly array $extensions = [])
    {
        parent::__construct($message);
    }

    /** @return array<string, mixed> */
    public function getExtensions(): array
    {
        return $this->extensions;
    }
}
