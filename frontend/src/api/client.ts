import { NextFrameClient } from '@nextframe/shared';

const DEFAULT_BACKEND = 'http://127.0.0.1:8001';

let _client: NextFrameClient | null = null;

export function getClient(baseUrl?: string): NextFrameClient {
  if (!_client || baseUrl) {
    _client = new NextFrameClient(baseUrl ?? DEFAULT_BACKEND);
  }
  return _client;
}

export function resetClient(baseUrl: string) {
  _client = new NextFrameClient(baseUrl);
}
