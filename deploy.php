<?php
// The former web-upload endpoint is retired. Publish static files via FTPS.
http_response_code(410);
header('Content-Type: text/plain; charset=utf-8');
echo "Gone\n";
