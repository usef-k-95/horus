/* The meeting bot's voice, in Horus's own page (15 Dec 2026).

The bot shows this page as its camera tile. The page hears the meeting through getUserMedia, which the bot
provider connects to the meeting's sound, and plays Horus's voice through an audio element, whose sound the
provider sends into the meeting. Between the two runs a WebRTC link to the voice service on Horus's own
machine, in the shape pipecat's own browser client gives it: an offer posted to `voice/offer`, the audio on
the first transceiver, and on a data channel the keep-alive pings (one a second) and the RTVI ready handshake.

The page keeps that link up by itself. Whenever the link fails, closes, stops carrying Horus's audio, or the
service ends it, the page opens a new one: at once, then after 0.25, 0.5 and 1 s, then every 2 s, and every 5 s
after ten failures in a row, with no limit, until the service answers that the meeting has ended. It reports what happens to `voice/log` as kinds and
numbers only, never sound or words.
*/
(function () {
  "use strict";

  var config = {};
  try { config = JSON.parse(document.getElementById("horus-config").textContent || "{}"); } catch (e) { config = {}; }
  var VERSION = "1";
  var player = document.getElementById("voice");
  var born = Date.now();
  var link = 0;            // the number of the newest link, from 1
  var failures = 0;        // links in a row that did not come up
  var finished = false;    // the meeting has ended: no more links
  var pc = null, channel = null;
  var mic = null, micAsked = null;
  var retryTimer = null, connectTimer = null, downTimer = null;
  var downSince = born;    // when the voice went down (the page starts without it)
  var upSince = 0;
  var watching = null;
  var playReported = 0;

  function now() { return Date.now(); }
  function secs(ms) { return Math.round(ms / 100) / 10; }
  function round2(x) { return Math.round(x * 100) / 100; }
  function errName(e) {
    var name = e && e.name;
    return String(name && name !== "Error" ? name : (e && e.message) || "error").slice(0, 80);
  }

  // ------------------------------------------------------------------ reports to the voice service
  var queue = [], sending = false;

  function report(kind, data) {
    var item = {kind: kind, link: link, t: secs(now() - born)};
    if (data) {
      for (var key in data) {
        if (Object.prototype.hasOwnProperty.call(data, key) && data[key] !== null && data[key] !== undefined) item[key] = data[key];
      }
    }
    queue.push(item);
    if (queue.length > 40) queue.splice(0, queue.length - 40);
    flush();
  }

  function flush() {
    if (sending || !queue.length) return;
    sending = true;
    var batch = queue.splice(0, 20);
    fetch("voice/log", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({events: batch}), cache: "no-store", keepalive: true})
      .catch(function () {})
      .then(function () {
        sending = false;
        if (queue.length) setTimeout(flush, 250);
      });
  }

  // ------------------------------------------------------------------ a steady one-second tick
  // From a worker where possible: a page's own timers can be slowed, and the service counts the link as live only
  // while a ping arrives at least every 3 s.
  var tickers = [];

  function tick() {
    for (var i = 0; i < tickers.length; i++) {
      try { tickers[i](); } catch (e) { /* one listener's error must not stop the others */ }
    }
  }

  (function startTicking() {
    try {
      var source = new Blob(["setInterval(function(){postMessage(0)},1000)"], {type: "text/javascript"});
      var worker = new Worker(URL.createObjectURL(source));
      worker.onmessage = tick;
      worker.onerror = function () { setInterval(tick, 1000); };
    } catch (e) {
      setInterval(tick, 1000);
    }
  })();

  // ------------------------------------------------------------------ the meeting's sound
  function meetingAudio() {
    if (mic && mic.getAudioTracks().some(function (t) { return t.readyState === "live"; })) return Promise.resolve(mic);
    if (micAsked) return micAsked;
    var devices = navigator.mediaDevices;
    if (!devices || !devices.getUserMedia) {
      report("meeting_audio_failed", {error: "getUserMedia is not available"});
      return Promise.resolve(null);
    }
    micAsked = devices.getUserMedia({audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false}, video: false})
      .then(function (stream) {
        mic = stream;
        var track = stream.getAudioTracks()[0];
        var settings = track && track.getSettings ? track.getSettings() : {};
        report("meeting_audio", {rate: settings.sampleRate || 0, channels: settings.channelCount || 0});
        if (track) {
          track.addEventListener("ended", function () {
            report("meeting_audio_ended");
            mic = null;
            meetingAudio().then(function (fresh) {
              if (fresh) useMeetingAudio(fresh);
            });
          });
        }
        return stream;
      })
      .catch(function (e) {
        report("meeting_audio_failed", {error: errName(e)});
        return null;
      })
      .then(function (stream) {
        micAsked = null;
        return stream;
      });
    return micAsked;
  }

  // getUserMedia normally answers at once, but in the first browser test of this page it took 11 s (15 Dec 2026).
  // A link waits for it 3 s at most and then goes ahead without the meeting's sound, so that Horus can speak; the
  // sound is put on the link as soon as it comes, with no new offer.
  function withMeetingAudio() {
    var asked = meetingAudio();
    var waited = new Promise(function (resolve) { setTimeout(function () { resolve(false); }, 3000); });
    return Promise.race([asked, waited]).then(function (stream) {
      if (stream !== false) return stream;
      report("meeting_audio_slow");
      asked.then(function (late) { if (late) useMeetingAudio(late); });
      return null;
    });
  }

  function useMeetingAudio(stream) {
    var track = stream && stream.getAudioTracks()[0];
    var transceiver = pc && pc.getTransceivers()[0];
    if (track && transceiver && transceiver.sender && transceiver.sender.track !== track) {
      transceiver.sender.replaceTrack(track).catch(function () {});
    }
  }

  // ------------------------------------------------------------------ one link
  function send(dc, text) {
    try { if (dc && dc.readyState === "open") dc.send(text); } catch (e) { /* the close handler deals with it */ }
  }

  function gathered(conn, ms) {
    if (conn.iceGatheringState === "complete") return Promise.resolve();
    return new Promise(function (resolve) {
      var done = false;
      function finish() {
        if (done) return;
        done = true;
        conn.removeEventListener("icegatheringstatechange", check);
        resolve();
      }
      function check() { if (conn.iceGatheringState === "complete") finish(); }
      conn.addEventListener("icegatheringstatechange", check);
      setTimeout(finish, ms);
    });
  }

  function connect(why) {
    if (finished) return;
    clearTimeout(retryTimer);
    retryTimer = null;
    close();
    link += 1;
    var mine = link;
    var started = now();
    report("connecting", {why: why, failures: failures});
    withMeetingAudio().then(function (stream) {
      if (mine !== link || finished) return null;
      var conn = new RTCPeerConnection({iceServers: config.ice || [], bundlePolicy: "max-bundle"});
      pc = conn;
      clearTimeout(connectTimer);
      connectTimer = setTimeout(function () {
        if (mine === link && pc === conn && conn.connectionState !== "connected" && !finished) {
          report("connect_timeout", {state: conn.connectionState, ice: conn.iceConnectionState});
          retry("the link did not come up within 12 s");
        }
      }, 12000);
      var track = stream ? stream.getAudioTracks()[0] : null;
      if (track) conn.addTransceiver(track, {direction: "sendrecv", streams: [stream]});
      else conn.addTransceiver("audio", {direction: "sendrecv"});  // Horus can still speak, and the report says why it cannot hear
      var dc = conn.createDataChannel("chat", {ordered: true});
      channel = dc;
      dc.onopen = function () {
        if (pc !== conn) return;
        send(dc, "ping");
        send(dc, JSON.stringify({label: "rtvi-ai", type: "client-ready", id: "horus-page-" + mine, data: {version: "2.4.0", about: {library: "horus-bot-page", library_version: VERSION, platform: "browser"}}}));
      };
      dc.onclose = function () { if (pc === conn) lost("the data channel closed"); };
      dc.onmessage = function (event) { if (pc === conn) heard(event.data, started); };
      conn.ontrack = function (event) {
        if (pc !== conn) return;
        player.srcObject = (event.streams && event.streams[0]) || new MediaStream([event.track]);
        play();
      };
      conn.onconnectionstatechange = function () { if (pc === conn) changed(conn, started); };
      return conn.createOffer()
        .then(function (offer) { return conn.setLocalDescription(offer); })
        .then(function () { return gathered(conn, 2500); })
        .then(function () {
          if (pc !== conn) return null;
          return fetch("voice/offer", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            cache: "no-store",
            body: JSON.stringify({sdp: conn.localDescription.sdp, type: conn.localDescription.type, link: mine, why: why})
          });
        })
        .then(function (response) {
          if (!response || pc !== conn) return null;
          if (response.status === 410) {
            // Only 410 is final: the service says this meeting is over. A 404 or a 5xx can come from the tunnel while
            // the service is briefly unreachable (ngrok answers 404 for an endpoint that is offline), so those retry.
            finish("the meeting has ended");
            return null;
          }
          if (!response.ok) throw new Error("the voice service refused the offer (HTTP " + response.status + ")");
          return response.json();
        })
        .then(function (answer) {
          if (!answer || pc !== conn) return null;
          return conn.setRemoteDescription({type: answer.type, sdp: answer.sdp});
        });
    }).catch(function (e) {
      if (mine !== link || finished) return;
      report("connect_failed", {error: errName(e), after_s: secs(now() - started)});
      retry("the link could not be set up");
    });
  }

  function route(conn) {
    return conn.getStats().then(function (stats) {
      var pair = null;
      stats.forEach(function (s) {
        if (s.type === "transport" && s.selectedCandidatePairId) pair = stats.get(s.selectedCandidatePairId) || pair;
      });
      if (!pair) {
        stats.forEach(function (s) { if (s.type === "candidate-pair" && s.nominated && s.state === "succeeded") pair = s; });
      }
      if (!pair) return "unknown";
      var local = stats.get(pair.localCandidateId) || {};
      var remote = stats.get(pair.remoteCandidateId) || {};
      return (local.candidateType || "?") + " to " + (remote.candidateType || "?") + " over " + (local.protocol || "?");
    }).catch(function () { return "unknown"; });
  }

  function changed(conn, started) {
    var state = conn.connectionState;
    if (state === "connected") {
      clearTimeout(connectTimer);
      failures = 0;
      upSince = now();
      var outage = downSince ? secs(now() - downSince) : null;
      downSince = 0;
      clearTimeout(downTimer);
      showDown(false);
      var mine = link;
      route(conn).then(function (way) { report("connected", {after_s: secs(now() - started), outage_s: outage, route: way, link: mine}); });
      watching = {conn: conn, since: now(), packets: -1, changed: now(), first: 0, samples: [], before: null};
    } else if (state === "disconnected") {
      report("interrupted");
      setTimeout(function () {
        if (pc === conn && conn.connectionState === "disconnected") lost("the link stayed interrupted for 2 s");
      }, 2000);
    } else if (state === "failed" || state === "closed") {
      lost("the link " + state);
    }
  }

  function heard(data, started) {
    if (typeof data !== "string") return;
    var message;
    try { message = JSON.parse(data); } catch (e) { return; }
    if (!message || typeof message !== "object") return;
    if (message.type === "signalling" && message.message) {
      if (message.message.type === "peerLeft") lost("the voice service ended the link");
      return;
    }
    if (message.label !== "rtvi-ai") return;
    if (message.type === "bot-ready") report("ready", {after_s: secs(now() - started)});
    else if (message.type === "error" || message.type === "error-response") report("service_error");
  }

  function play() {
    var attempt = player.play();
    if (attempt && attempt.catch) {
      attempt.catch(function (e) {
        if (playReported !== link) {
          playReported = link;
          report("playback_blocked", {error: errName(e)});
        }
        setTimeout(function () { if (player.srcObject) play(); }, 1000);
      });
    }
  }

  function lost(why) {
    if (finished || retryTimer) return;
    report("lost", {why: why, held_s: upSince ? secs(now() - upSince) : 0});
    upSince = 0;
    if (!downSince) downSince = now();
    retry(why);
  }

  function retry(why) {
    if (finished || retryTimer) return;
    close();
    failures += 1;
    // At once, then 0.25, 0.5, 1 and 2 s; after ten failures in a row, every 5 s, so that a long outage of the tunnel
    // or the service does not become a stream of offers. It never gives up: only the meeting's end stops it.
    var wait = failures <= 1 ? 0 : failures <= 10 ? Math.min(2000, 250 * Math.pow(2, failures - 2)) : 5000;
    retryTimer = setTimeout(function () {
      retryTimer = null;
      connect(why);
    }, wait);
    if (!downSince) downSince = now();
    clearTimeout(downTimer);
    downTimer = setTimeout(function () { if (downSince && !finished) showDown(true); }, 2000);
  }

  function close() {
    clearTimeout(connectTimer);
    watching = null;
    var conn = pc, dc = channel;
    pc = null;
    channel = null;
    if (dc) {
      dc.onopen = dc.onclose = dc.onmessage = null;
      try { dc.close(); } catch (e) { /* already closed */ }
    }
    if (conn) {
      conn.onconnectionstatechange = null;
      conn.ontrack = null;
      try { conn.close(); } catch (e) { /* already closed */ }
    }
  }

  function finish(why) {
    if (finished) return;
    finished = true;
    clearTimeout(retryTimer);
    clearTimeout(downTimer);
    close();
    showDown(false);
    report("finished", {why: why});
  }

  function showDown(down) {
    document.body.classList.toggle("down", !!down);
  }

  // ------------------------------------------------------------------ every second: the ping, and the link's numbers
  tickers.push(function () {
    if (channel) send(channel, "ping");
  });

  tickers.push(function () {
    var w = watching;
    if (!w || !pc || w.conn !== pc || pc.connectionState !== "connected") return;
    pc.getStats().then(function (stats) {
      if (watching !== w || w.conn !== pc) return;
      var sample = {at: now()};
      stats.forEach(function (s) {
        if (s.type === "inbound-rtp" && s.kind === "audio") {
          sample.got = s.packetsReceived || 0;
          sample.gotLost = s.packetsLost || 0;
          if (typeof s.jitter === "number") sample.jitter = s.jitter;
          if (typeof s.audioLevel === "number") sample.level = s.audioLevel;
        } else if (s.type === "outbound-rtp" && s.kind === "audio") {
          sample.sent = s.packetsSent || 0;
        } else if (s.type === "remote-inbound-rtp" && s.kind === "audio") {
          sample.sentLost = s.packetsLost || 0;
          if (typeof s.roundTripTime === "number") sample.rtt = s.roundTripTime;
        } else if (s.type === "media-source" && s.kind === "audio") {
          if (typeof s.audioLevel === "number") sample.meeting = s.audioLevel;
        } else if (s.type === "candidate-pair" && s.nominated && s.state === "succeeded") {
          if (typeof s.currentRoundTripTime === "number") sample.pairRtt = s.currentRoundTripTime;
        }
      });
      var got = sample.got || 0;
      if (got !== w.packets) {
        w.packets = got;
        w.changed = now();
        if (got > 0 && !w.first) {
          w.first = now();
          report("horus_audio", {after_s: secs(now() - w.since)});
        }
      } else if (w.first && now() - w.changed > 3000) {
        report("horus_audio_stalled", {packets: got});
        lost("Horus's audio stopped arriving");
        return;
      } else if (!w.first && now() - w.since > 20000) {
        report("horus_audio_missing");
        lost("no audio from Horus 20 s after the link came up");
        return;
      }
      w.samples.push(sample);
      if (w.samples.length >= 5) {
        report("quality", summary(w.samples, w.before));
        w.before = w.samples[w.samples.length - 1];
        w.samples = [];
      }
    }).catch(function () { /* the next tick tries again */ });
  });

  function most(samples, key) {
    var best = null;
    for (var i = 0; i < samples.length; i++) {
      var v = samples[i][key];
      if (typeof v === "number" && (best === null || v > best)) best = v;
    }
    return best;
  }

  function summary(samples, before) {
    var first = before || samples[0], last = samples[samples.length - 1];
    var span = Math.max((last.at - first.at) / 1000, 0.001);
    var out = {span_s: Math.round(span)};
    if (typeof last.got === "number") {
      out.in_pps = Math.round((last.got - (first.got || 0)) / span);
      out.in_lost = (last.gotLost || 0) - (first.gotLost || 0);
    }
    var jitter = most(samples, "jitter");
    if (jitter !== null) out.jitter_ms = Math.round(jitter * 1000);
    var level = most(samples, "level");
    if (level !== null) out.horus_level = round2(level);
    if (typeof last.sent === "number") out.out_pps = Math.round((last.sent - (first.sent || 0)) / span);
    if (typeof last.sentLost === "number") out.out_lost = last.sentLost - (first.sentLost || 0);
    var meeting = most(samples, "meeting");
    if (meeting !== null) out.meeting_level = round2(meeting);
    var rtt = typeof last.rtt === "number" ? last.rtt : last.pairRtt;
    if (typeof rtt === "number") out.rtt_ms = Math.round(rtt * 1000);
    return out;
  }

  window.addEventListener("pagehide", function () {
    try {
      navigator.sendBeacon("voice/log", JSON.stringify({events: [{kind: "page_closed", link: link, t: secs(now() - born)}]}));
    } catch (e) { /* the page is going anyway */ }
  });

  report("page_loaded", {chrome: (navigator.userAgent.match(/Chrome\/(\d+)/) || [])[1] || "?"});
  connect("the page opened");
})();
