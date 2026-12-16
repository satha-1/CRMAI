import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { USE_MOCK, session } from './client';

/** Opens a WebSocket on a path under /api/v1 and calls onEvent for each event; reconnects after a drop.
 * Pages keep polling, so the socket only makes updates arrive sooner (CRM-49). */
export function useSocket(path: string | null, onEvent: (event: { type: string; conversation_id?: string }) => void) {
  useEffect(() => {
    if (USE_MOCK || !path) return;
    let socket: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const open = () => {
      const url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/v1${path}`;
      socket = new WebSocket(url.replace('{jwt}', encodeURIComponent(session.accessToken() ?? '')));
      socket.onmessage = (m) => { try { onEvent(JSON.parse(m.data)); } catch { /* not ours */ } };
      // A refused or dropped socket (expired token, restart) is retried; a fresh token is used each time.
      socket.onclose = () => { if (!stopped) retry = setTimeout(open, 5000); };
    };
    open();
    return () => { stopped = true; clearTimeout(retry); socket?.close(); };
  }, [path]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** Staff console: refetch the inbox and the bell when the server says something changed. */
export function useLiveUpdates(organizationId: string | null | undefined) {
  const qc = useQueryClient();
  const refresh = (...names: string[]) => qc.invalidateQueries({ predicate: (q) => names.includes(String(q.queryKey[1])) });
  useSocket(organizationId ? `/ws/inbox?jwt={jwt}&organization_id=${organizationId}` : null, (e) => {
    if (e.type === 'message.created') refresh('conversations', 'messages');
    if (e.type === 'notification.created') refresh('notifications');
  });
}
