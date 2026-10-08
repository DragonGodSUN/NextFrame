import { NextFrameClient } from '@nextframe/shared';
import { defaultBackendUrl } from './backendUrl';

let _client: NextFrameClient | null = null;

export function getClient(baseUrl?: string): NextFrameClient {
  if (!_client || baseUrl) {
    _client = new NextFrameClient(baseUrl ?? defaultBackendUrl());
  }
  return _client;
}

export function resetClient(baseUrl: string) {
  _client = new NextFrameClient(baseUrl);
}
