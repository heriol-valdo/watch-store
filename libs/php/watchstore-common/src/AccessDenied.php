<?php
declare(strict_types=1);

namespace WatchStore\Common;

final class AccessDenied extends \RuntimeException
{
    public function __construct(public readonly int $httpCode, public readonly string $reason)
    {
        parent::__construct($reason, $httpCode);
    }

    public function errorCode(): string
    {
        return $this->httpCode === 401 ? 'UNAUTHENTICATED' : 'FORBIDDEN';
    }
}
