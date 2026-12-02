"""Browser-specific setup for the generated Pyxel Web app."""

ALT_DIGIT_GUARD = """<script>
window.addEventListener(
  "keydown",
  (event) => {
    if (event.altKey && /^[0-9]$/.test(event.key)) {
      event.stopImmediatePropagation();
    }
  },
  true,
);
</script>
"""

RTC_BRIDGE = """<script>
window.pyxelRtc = (() => {
  const peers = new Map();
  let onSignal = () => {};
  let onData = () => {};
  let onState = () => {};

  function emitSignal(id, signal) {
    onSignal(id, JSON.stringify(signal));
  }

  function emitState(id, state) {
    onState(id, state);
  }

  function attachChannel(id, entry, channel) {
    entry.channel = channel;
    channel.onopen = () => emitState(id, "connected");
    channel.onclose = () => emitState(id, "disconnected");
    channel.onerror = () => emitState(id, "failed");
    channel.onmessage = (event) => onData(id, String(event.data));
  }

  function flushCandidates(id, entry) {
    entry.descriptionSent = true;
    for (const candidate of entry.pendingCandidates) {
      emitSignal(id, { type: "candidate", candidate });
    }
    entry.pendingCandidates = [];
  }

  function getPeer(id, initiate) {
    const existing = peers.get(id);
    if (existing) return existing;

    const pc = new RTCPeerConnection({
      iceServers: [{ urls: "stun:stun.l.google.com:19302" }],
    });
    const entry = {
      pc,
      channel: null,
      descriptionSent: false,
      pendingCandidates: [],
      signalQueue: Promise.resolve(),
    };
    peers.set(id, entry);

    pc.onicecandidate = (event) => {
      if (!event.candidate) return;
      const candidate = event.candidate.toJSON();
      if (entry.descriptionSent) {
        emitSignal(id, { type: "candidate", candidate });
      } else {
        entry.pendingCandidates.push(candidate);
      }
    };
    pc.onconnectionstatechange = () => emitState(id, pc.connectionState);
    pc.ondatachannel = (event) => attachChannel(id, entry, event.channel);

    if (initiate) {
      attachChannel(
        id,
        entry,
        pc.createDataChannel("state", { ordered: false, maxRetransmits: 0 }),
      );
      pc.createOffer()
        .then((offer) => pc.setLocalDescription(offer))
        .then(() => {
          emitSignal(id, { type: "offer", sdp: pc.localDescription.sdp });
          flushCandidates(id, entry);
        })
        .catch((error) => {
          console.error("WebRTC offer failed", error);
          emitState(id, "failed");
        });
    }

    return entry;
  }

  function handleSignal(id, rawSignal) {
    const entry = getPeer(id, false);
    entry.signalQueue = entry.signalQueue
      .then(async () => {
        const signal = JSON.parse(rawSignal);
        if (signal.type === "offer") {
          await entry.pc.setRemoteDescription({ type: "offer", sdp: signal.sdp });
          const answer = await entry.pc.createAnswer();
          await entry.pc.setLocalDescription(answer);
          emitSignal(id, { type: "answer", sdp: entry.pc.localDescription.sdp });
          flushCandidates(id, entry);
        } else if (signal.type === "answer") {
          await entry.pc.setRemoteDescription({ type: "answer", sdp: signal.sdp });
        } else if (signal.type === "candidate" && signal.candidate) {
          await entry.pc.addIceCandidate(signal.candidate);
        }
      })
      .catch((error) => {
        console.error("WebRTC signaling failed", error);
        emitState(id, "failed");
      });
  }

  return {
    supported: typeof RTCPeerConnection !== "undefined",
    setCallbacks(signal, data, state) {
      onSignal = signal;
      onData = data;
      onState = state;
    },
    startPeer(id, initiate) {
      getPeer(id, initiate);
    },
    handleSignal,
    send(id, payload) {
      const channel = peers.get(id)?.channel;
      if (
        !channel ||
        channel.readyState !== "open" ||
        channel.bufferedAmount > 128000
      ) {
        return false;
      }
      try {
        channel.send(payload);
        return true;
      } catch {
        emitState(id, "failed");
        return false;
      }
    },
    removePeer(id) {
      const entry = peers.get(id);
      if (!entry) return;
      peers.delete(id);
      entry.pc.close();
    },
    close() {
      for (const id of peers.keys()) this.removePeer(id);
    },
  };
})();
</script>
"""


def guard_browser_tab_shortcuts(html: str) -> str:
    script_start = html.find("<script src=")
    if script_start == -1:
        raise ValueError("Pyxel HTML is missing its runtime script tag")
    return html[:script_start] + ALT_DIGIT_GUARD + RTC_BRIDGE + html[script_start:]
