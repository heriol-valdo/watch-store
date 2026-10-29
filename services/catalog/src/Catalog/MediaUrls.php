<?php
declare(strict_types=1);

namespace App\Catalog;

use Aws\S3\S3Client;

/** URL présignées de courte durée vers le bucket MinIO des images : le bucket reste privé. */
final class MediaUrls
{
    private S3Client $s3;

    public function __construct()
    {
        $this->s3 = new S3Client([
            'version' => 'latest', 'region' => 'us-east-1', 'use_path_style_endpoint' => true,
            'endpoint' => getenv('MEDIA_PUBLIC_ENDPOINT') ?: 'http://localhost:9000',
            'credentials' => ['key' => getenv('MINIO_MEDIA_KEY'), 'secret' => getenv('MINIO_MEDIA_SECRET')],
        ]);
    }

    public function presigned(string $objectKey): string
    {
        $cmd = $this->s3->getCommand('GetObject', ['Bucket' => 'watchstore-media', 'Key' => $objectKey]);
        return (string) $this->s3->createPresignedRequest($cmd, '+10 minutes')->getUri();
    }
}
