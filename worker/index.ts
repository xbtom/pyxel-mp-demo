import { DurableObject } from "cloudflare:workers";

export interface Env {
  ASSETS: Fetcher;
  ROOMS: DurableObjectNamespace<GameRoom>;
}

interface PlayerState {
  id: string;
  color: number;
  p2pReady: boolean;
  x: number;
  y: number;
  vx: number;
  vy: number;
  facing: number;
  onGround: boolean;
}

const PLAYER_COLORS = [8, 12, 14, 10, 15, 11, 13, 9];

function sanitizeRoomName(raw: string | null): string {
  const cleaned = (raw ?? "lobby").replace(/[^a-zA-Z0-9_-]/g, "").slice(0, 24);
  return cleaned || "lobby";
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export class GameRoom extends DurableObject<Env> {
  async fetch(request: Request): Promise<Response> {
    if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket") {
      return new Response("Expected Upgrade: websocket", { status: 426 });
    }

    const url = new URL(request.url);
    const room = sanitizeRoomName(url.searchParams.get("room"));

    const existingPlayers: Record<string, PlayerState> = {};
    const usedPlayerNumbers = new Set<number>();
    const existingSockets = this.ctx.getWebSockets();
    for (const sock of existingSockets) {
      const attached = sock.deserializeAttachment() as PlayerState | null;
      if (attached?.id) {
        existingPlayers[attached.id] = attached;
        const match = /^P([1-9]\d*)$/.exec(attached.id);
        if (match) {
          usedPlayerNumbers.add(Number(match[1]));
        }
      }
    }

    let playerNumber = 1;
    while (usedPlayerNumbers.has(playerNumber)) {
      playerNumber += 1;
    }

    const player: PlayerState = {
      id: `P${playerNumber}`,
      color: PLAYER_COLORS[(playerNumber - 1) % PLAYER_COLORS.length],
      p2pReady: false,
      x: 40 + ((playerNumber - 1) % 6) * 32,
      y: 118,
      vx: 0,
      vy: 0,
      facing: 1,
      onGround: true,
    };

    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair);

    this.ctx.acceptWebSocket(server);
    server.serializeAttachment(player);

    server.send(
      JSON.stringify({
        type: "welcome",
        id: player.id,
        color: player.color,
        x: player.x,
        y: player.y,
        room,
        players: existingPlayers,
      }),
    );

    const joinMsg = JSON.stringify({ type: "join", player });
    for (const sock of existingSockets) {
      try {
        sock.send(joinMsg);
      } catch {
        // Ignore sockets that are already closing
      }
    }

    return new Response(null, { status: 101, webSocket: client });
  }

  async webSocketMessage(
    ws: WebSocket,
    message: string | ArrayBuffer,
  ): Promise<void> {
    if (typeof message !== "string" || message.length > 16 * 1024) {
      return;
    }

    let data: Record<string, unknown>;
    try {
      const parsed = JSON.parse(message);
      if (!parsed || typeof parsed !== "object") return;
      data = parsed as Record<string, unknown>;
    } catch {
      return;
    }

    if (data.type === "ping") {
      try {
        ws.send(
          JSON.stringify({ type: "pong", t: data.t ?? Date.now() / 1000 }),
        );
      } catch {
        // Ignore send errors
      }
      return;
    }

    const current = ws.deserializeAttachment() as PlayerState | null;
    if (!current) {
      return;
    }

    if (data.type === "peer-ready") {
      current.p2pReady = true;
      ws.serializeAttachment(current);

      const peers: string[] = [];
      for (const sock of this.ctx.getWebSockets()) {
        if (sock === ws) continue;
        const peer = sock.deserializeAttachment() as PlayerState | null;
        if (!peer?.id) continue;
        if (peer.p2pReady) peers.push(peer.id);
        try {
          sock.send(JSON.stringify({ type: "peer-ready", id: current.id }));
        } catch {
          // Ignore sockets that are already closing
        }
      }
      ws.send(JSON.stringify({ type: "peer-list", peers }));
      return;
    }

    if (data.type === "signal") {
      const targetId = data.to;
      if (
        typeof targetId !== "string" ||
        targetId.length > 32 ||
        !data.signal ||
        typeof data.signal !== "object"
      ) {
        return;
      }

      for (const sock of this.ctx.getWebSockets()) {
        if (sock === ws) continue;
        const peer = sock.deserializeAttachment() as PlayerState | null;
        if (peer?.id !== targetId || !peer.p2pReady) continue;
        try {
          sock.send(
            JSON.stringify({
              type: "signal",
              from: current.id,
              signal: data.signal,
            }),
          );
        } catch {
          // Ignore sockets that are already closing
        }
        return;
      }
      return;
    }

    if (data.type !== "state") {
      return;
    }

    const next: PlayerState = {
      id: current.id,
      color: current.color,
      p2pReady: current.p2pReady,
      x: Number.isFinite(data.x) ? clamp(Number(data.x), 4, 244) : current.x,
      y: Number.isFinite(data.y) ? clamp(Number(data.y), 0, 118) : current.y,
      vx: Number.isFinite(data.vx)
        ? clamp(Number(data.vx), -10, 10)
        : current.vx,
      vy: Number.isFinite(data.vy)
        ? clamp(Number(data.vy), -10, 10)
        : current.vy,
      facing: data.facing === -1 ? -1 : 1,
      onGround: Boolean(data.onGround),
    };

    ws.serializeAttachment(next);
    this.broadcast(ws, JSON.stringify({ type: "state", player: next }));
  }

  async webSocketClose(
    ws: WebSocket,
    code: number,
    reason: string,
  ): Promise<void> {
    const state = ws.deserializeAttachment() as PlayerState | null;
    try {
      ws.close(code, reason);
    } catch {
      // Ignore already-closed socket errors
    }
    if (state?.id) {
      this.broadcast(ws, JSON.stringify({ type: "leave", id: state.id }));
    }
  }

  async webSocketError(ws: WebSocket): Promise<void> {
    const state = ws.deserializeAttachment() as PlayerState | null;
    try {
      ws.close(1011, "WebSocket error");
    } catch {
      // Ignore already-closed socket errors
    }
    if (state?.id) {
      this.broadcast(ws, JSON.stringify({ type: "leave", id: state.id }));
    }
  }

  private broadcast(sender: WebSocket, payload: string): void {
    for (const sock of this.ctx.getWebSockets()) {
      if (sock === sender) continue;
      try {
        sock.send(payload);
      } catch {
        // Ignore closed sockets
      }
    }
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    if (url.pathname === "/ws") {
      const room = sanitizeRoomName(url.searchParams.get("room"));
      const id = env.ROOMS.idFromName(room);
      const stub = env.ROOMS.get(id);
      return stub.fetch(request);
    }

    if (url.pathname === "/api/health") {
      return Response.json({ ok: true });
    }

    return env.ASSETS.fetch(request);
  },
} satisfies ExportedHandler<Env>;
