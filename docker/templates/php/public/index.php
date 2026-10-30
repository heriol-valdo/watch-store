<?php
// Point de départ du service __NAME__ (PHP) : à remplacer par le vrai code (Symfony).
// Respecte déjà les conventions : /healthz, /metrics, logs JSON au format commun sur la sortie standard.
declare(strict_types=1);

$service = getenv('SERVICE_NAME') ?: '__NAME__';
$path = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH);
file_put_contents('php://stdout', json_encode(['ts' => date(DATE_ATOM), 'level' => 'info', 'service' => $service,
    'language' => 'php', 'category' => 'access', 'msg' => 'request', 'method' => $_SERVER['REQUEST_METHOD'] ?? '', 'path' => $path]) . "\n");

if ($path === '/healthz') {
    header('Content-Type: application/json');
    echo json_encode(['status' => 'ok', 'service' => $service]);
} elseif ($path === '/metrics') {
    header('Content-Type: text/plain; version=0.0.4');
    echo "# HELP watchstore_up Service démarré\n# TYPE watchstore_up gauge\nwatchstore_up{service=\"$service\"} 1\n";
} else {
    http_response_code(404);
    header('Content-Type: application/json');
    echo json_encode(['code' => 'NOT_FOUND', 'message' => 'Route non implémentée', 'trace_id' => null]);
}
