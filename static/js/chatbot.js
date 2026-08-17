/*
 * ACE BOT front-end.
 *
 * VOICE:
 *   Speech-to-text  -> window.SpeechRecognition  (Web Speech API, in-browser)
 *   Text-to-speech  -> POST /chat/tts/           (Kokoro, on our own server)
 *
 * Speech recognition is built into Chrome and Edge. Firefox does not support
 * it -- the mic button hides itself there and typing still works. That is a
 * known limitation of the Web Speech API, not of this application.
 *
 * Speech synthesis is NOT done in the browser. The browser's speechSynthesis
 * voices are robotic, so the server generates the audio with the local Kokoro
 * neural model and sends back a WAV. If the model files aren't installed the
 * endpoint returns 503 and the bot simply stays quiet -- the reply is still
 * shown as text, so nothing breaks.
 */
(function () {
  "use strict";

  var panel    = document.getElementById("ace-panel");
  var launcher = document.getElementById("ace-launcher");
  var closeBtn = document.getElementById("ace-close");
  var body     = document.getElementById("ace-body");
  var input    = document.getElementById("ace-input");
  var sendBtn  = document.getElementById("ace-send");
  var micBtn   = document.getElementById("ace-mic");
  var status   = document.getElementById("ace-status");
  var speakBtn = document.getElementById("ace-speak-toggle");

  if (!panel) { return; }

  /* Both voice controls start OFF. Audio that begins on its own is startling
     on a storefront -- someone browsing at work or in a lecture should not be
     ambushed by a talking shop. The customer switches speech on when they
     want it, and the slashed icons make that state obvious at a glance. */
  var speakReplies = false;
  var busy = false;

  function csrf() {
    var el = document.querySelector("[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }

  function scroll() { body.scrollTop = body.scrollHeight; }

  /* Escape HTML, then render the little bit of markdown the model emits
     (**bold** and *italic*) so replies don't show raw asterisks. */
  function renderMarkdown(text) {
    var safe = text
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    safe = safe.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    safe = safe.replace(/(^|[^*])\*([^*]+)\*/g, "$1<em>$2</em>");
    return safe.replace(/\n/g, "<br>");
  }

  function addMessage(text, who) {
    var div = document.createElement("div");
    div.className = "ace-msg " + (who === "user" ? "ace-user" : "ace-bot");
    if (who === "user") {
      div.textContent = text;               // never render user input as HTML
    } else {
      div.innerHTML = renderMarkdown(text);  // bot text is ours -- safe to format
    }
    body.appendChild(div);
    scroll();
    return div;
  }

  /* Thumbs up/down under each bot reply -- this populates ChatLog.was_helpful,
     which produces the resolution-rate metric. */
  function addFeedback(logId, meta) {
    var row = document.createElement("div");
    row.className = "ace-meta";
    row.innerHTML = meta + " &nbsp;";

    ["👍", "👎"].forEach(function (icon, i) {
      var b = document.createElement("button");
      b.textContent = icon;
      b.onclick = function () {
        fetch("/chat/feedback/", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
          body: JSON.stringify({ log_id: logId, helpful: i === 0 })
        });
        row.innerHTML = meta + " &nbsp;<i>thanks for the feedback</i>";
      };
      row.appendChild(b);
    });

    body.appendChild(row);
    scroll();
  }

  /* ---------------- Voice output (text-to-speech) ----------------
     All speech comes from our own server: POST reply text to /chat/tts/, get
     a WAV back, play it. The voice is fixed server-side, so there is nothing
     to choose here.

     LATENCY: Kokoro takes roughly a second per sentence to generate, so
     synthesising a whole four-line reply before playing anything would leave
     the customer staring at silence. Instead the reply is split into short
     chunks: we request chunk 1, start playing it the moment it lands, and
     generate chunk 2 while chunk 1 is still being spoken. Because a chunk
     takes longer to SAY than to GENERATE, playback stays ahead of synthesis
     and the speech runs continuously. Time-to-first-word drops from about
     four seconds to under one, which is the number that actually matters. */

  var TTS = window.ACE_TTS || { enabled: false };
  var currentAudio = null;
  var speakSeq = 0;                 // guards against out-of-order replies

  /* Chunk sizes RAMP UP. Generation time is roughly proportional to length,
     so the opening chunk is kept very short -- one sentence -- to get sound
     out of the speakers as fast as possible. Once audio is playing we have a
     few seconds of cover, so later chunks can be longer, which both reduces
     the number of requests and gives the model more context for natural
     intonation. Anything past the third chunk uses the last size. */
  /* Chunk sizes grow GEOMETRICALLY: 60, then x1.6 each time, capped at 300.

     The size curve is what decides whether the speech is gapless, and the
     ramp has to be gentle. A tiny first chunk starts fast but then stalls,
     because the much larger chunk behind it cannot be generated inside the
     couple of seconds the small one takes to speak. Growing by ~1.6x keeps
     each chunk's generation comfortably inside its predecessor's playback,
     so the lead compounds instead of collapsing. Modelled across a range of
     machine speeds, x1.6 gave continuous audio for ~500ms more wait at the
     start; steeper ramps started sooner and then broke up. */
  var CHUNK_FIRST = 60, CHUNK_GROWTH = 1.6, CHUNK_MAX = 300;

  function stripMarkup(text) {
    return text.replace(/\*\*/g, "").replace(/\*/g, "").replace(/`/g, "");
  }

  /* Break a reply into speakable units, then pack those into chunks.

     Lines are handled before sentences, because a numbered list item is a
     single unit of speech: splitting "1." from "Black Evening Gown" makes the
     bot say "one" and then pause before naming the product, which sounds
     broken. The leading number is bound to the text that follows it and can
     never be separated from it. */
  function speechUnits(text) {
    var units = [];

    text.split(/\n+/).forEach(function (line) {
      line = line.trim();
      if (!line) { return; }

      // Detach a leading list number so it isn't read as a sentence end,
      // then re-attach it to the first sentence of the item.
      var lead = "";
      var numbered = line.match(/^\d{1,2}[.)]\s*/);
      if (numbered) {
        lead = numbered[0];
        line = line.slice(lead.length);
      }

      var sentences = line.match(/[^.!?]+[.!?]*\s*/g) || [line];
      sentences.forEach(function (sentence, i) {
        sentence = sentence.trim();
        if (sentence) { units.push((i === 0 ? lead : "") + sentence); }
      });
    });

    return units;
  }

  function chunkForSpeech(text) {
    var chunks = [];
    var current = [];
    var length = 0;

    function limit() {
      return Math.min(
        CHUNK_MAX,
        Math.round(CHUNK_FIRST * Math.pow(CHUNK_GROWTH, chunks.length))
      );
    }
    function flush() {
      if (current.length) { chunks.push(current.join("\n")); }
      current = [];
      length = 0;
    }

    speechUnits(text).forEach(function (unit) {
      if (current.length && length + unit.length > limit()) { flush(); }
      current.push(unit);
      length += unit.length;
    });
    flush();

    return chunks.filter(function (c) { return /[a-z0-9]/i.test(c); });
  }

  function fetchChunk(text) {
    return fetch("/chat/tts/", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: JSON.stringify({ text: text })
    }).then(function (r) {
      if (!r.ok) { throw new Error("tts " + r.status); }
      return r.blob();
    });
  }

  /* Generation and playback are DECOUPLED.

     The obvious design -- start generating chunk N+1 when chunk N begins
     playing -- paces the server off the audio clock. It only sounds gapless
     if every chunk generates faster than the previous one takes to speak, and
     on a slower CPU it loses that race: you hear a pause after every
     sentence while the next chunk is still being made.

     So the fetch loop runs flat out from the moment the reply arrives,
     queueing finished audio into `buffer`. Playback just consumes whatever is
     ready. Generation is then always ahead by however much it managed during
     the previous chunks, instead of restarting from zero each time.

     Requests stay sequential on purpose: there is one Kokoro model on the
     server, so firing them in parallel would make them contend and finish
     later overall, not sooner. */
  var buffer = [];        // blobs, indexed by chunk
  var waiting = null;     // playback is stalled on this index

  function fetchAll(chunks, seq, i) {
    if (seq !== speakSeq || i >= chunks.length) { return; }
    fetchChunk(chunks[i])
      .then(function (blob) {
        if (seq !== speakSeq) { return; }
        buffer[i] = blob;
        if (waiting === i) { waiting = null; playIndex(chunks, i, seq); }
        fetchAll(chunks, seq, i + 1);   // straight on to the next one
      })
      .catch(function () {
        /* Model not installed, or synthesis failed. Stay silent -- the reply
           is already on screen as text, so the conversation still works. */
      });
  }

  function playIndex(chunks, i, seq) {
    if (seq !== speakSeq || !speakReplies || i >= chunks.length) { return; }

    var blob = buffer[i];
    if (!blob) { waiting = i; return; }   // resumed by fetchAll when it lands

    var url = URL.createObjectURL(blob);
    currentAudio = new Audio(url);
    currentAudio.onended = function () {
      URL.revokeObjectURL(url);
      buffer[i] = null;                    // done with it, let it be collected
      playIndex(chunks, i + 1, seq);
    };
    currentAudio.play();
  }

  function stopAudio() {
    speakSeq += 1;          // invalidates any chunk still in flight
    buffer = [];
    waiting = null;
    if (currentAudio) {
      currentAudio.pause();
      currentAudio = null;
    }
  }

  function speak(text) {
    if (!speakReplies || !TTS.enabled) { return; }
    stopAudio();
    var chunks = chunkForSpeech(stripMarkup(text));
    if (!chunks.length) { return; }
    var seq = speakSeq;
    fetchAll(chunks, seq, 0);     // start generating immediately
    playIndex(chunks, 0, seq);    // and wait on chunk 0
  }

  function send(text, mode) {
    if (busy) { return; }
    text = (text || input.value).trim();
    if (!text) { return; }

    busy = true;
    sendBtn.disabled = true;
    addMessage(text, "user");
    input.value = "";
    status.textContent = "";
    var typing = document.createElement("div");
    typing.className = "ace-msg ace-bot ace-typing";
    typing.innerHTML = "<span></span><span></span><span></span>";
    body.appendChild(typing); scroll();

    fetch("/chat/send/", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: JSON.stringify({ message: text, input_mode: mode || "text" })
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        typing.remove();
        status.textContent = "";
        if (data.error) { addMessage("Sorry - " + data.error, "bot"); return; }

        addMessage(data.reply, "bot");
        var tools = (data.tools_called || []).join(", ") || "no tool";
        addFeedback(data.log_id, data.response_time_ms + "ms &middot; " + tools);
        speak(data.reply);
        turns += 1;
        armIdleTimer();     // a new question means they are NOT finished yet
      })
      .catch(function () {
        if (typing.parentNode) { typing.remove(); }
        status.textContent = "";
        addMessage("I couldn't reach the server. Is it still running?", "bot");
      })
      .finally(function () {
        busy = false;
        sendBtn.disabled = false;
        input.focus();
      });
  }

  /* ---------------- Speech to text ---------------- */

  var Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  var recognition = null;

  if (Recognition) {
    recognition = new Recognition();
    recognition.lang = "en-US";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    recognition.onstart = function () {
      // Drop the slash while it is actually listening.
      micBtn.classList.remove("muted");
      micBtn.classList.add("listening");
      status.textContent = "Listening... speak now";
    };
    recognition.onresult = function (event) {
      var said = event.results[0][0].transcript;
      /* Someone who speaks to the bot expects it to speak back, so using the
         mic switches spoken replies on. They asked for audio by tapping the
         mic, so this is not the ambush that autoplay-by-default would be --
         and the toggle updates, so the new state is visible. */
      if (!speakReplies) { setSpeak(true); }
      /* input_mode "voice" is recorded in ChatLog so you can compare voice vs
         text usage and latency. */
      send(said, "voice");
    };
    recognition.onerror = function (e) {
      status.textContent = e.error === "not-allowed"
        ? "Microphone permission denied."
        : "Didn't catch that - try again.";
    };
    recognition.onend = function () {
      micBtn.classList.remove("listening");
      micBtn.classList.add("muted");        // back to off, slash returns
      if (status.textContent.indexOf("Listening") === 0) { status.textContent = ""; }
    };

    micBtn.onclick = function () {
      try { recognition.start(); } catch (e) { recognition.stop(); }
    };
  } else {
    micBtn.style.display = "none";
    status.textContent = "Voice input needs Chrome or Edge.";
  }

  /* ---------------- Post-interaction questionnaire ----------------
     POST-interaction is meant literally: never interrupt a conversation in
     progress. Asking mid-chat both annoys the customer and corrupts the data,
     because they are rating an exchange they have not finished having.

     So the survey waits for a signal that the customer is DONE:
       - they close the chat (the clearest signal there is), or
       - they go quiet for SURVEY_IDLE_MS with the panel still open.

     Either way we require SURVEY_MIN_TURNS real exchanges first, so we never
     ask someone who just opened the widget and typed "hi". One rating per
     session; declining is remembered so we never nag. */

  var SURVEY_MIN_TURNS = 2;
  var SURVEY_IDLE_MS = 75000;
  var turns = 0;
  var surveyShown = false;
  var surveyDone = false;
  var idleTimer = null;
  var closeAfterSurvey = false;

  var survey     = document.getElementById("ace-survey");
  var starBtns   = survey ? survey.querySelectorAll("#survey-stars button") : [];
  var surveyText = document.getElementById("survey-text");
  /* NOTE: deliberately NOT called sendBtn -- that name is already taken by the
     chat send button above, and re-declaring it here would silently hijack it. */
  var surveySend = document.getElementById("survey-send");
  var skipBtn    = document.getElementById("survey-skip");
  var labelEl    = document.getElementById("survey-label");
  var rating     = null;

  var LABELS = {
    5: "Excellent - it did exactly what I needed",
    4: "Good - helpful with minor issues",
    3: "Okay - it partly helped",
    2: "Poor - I had to work around it",
    1: "Very poor - it did not help at all"
  };

  function paintStars() {
    starBtns.forEach(function (b) {
      b.classList.toggle("lit", rating !== null && parseInt(b.dataset.v, 10) <= rating);
    });
    labelEl.textContent = rating ? LABELS[rating] : "";
    surveySend.disabled = rating === null;
  }

  starBtns.forEach(function (b) {
    b.onclick = function () { rating = parseInt(b.dataset.v, 10); paintStars(); };
  });

  function closeSurvey() {
    survey.classList.remove("show");
    surveyDone = true;
    if (closeAfterSurvey) {
      closeAfterSurvey = false;
      panel.classList.remove("open");
      stopAudio();
    }
  }

  if (surveySend) {
    surveySend.onclick = function () {
      fetch("/chat/rate/", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
        body: JSON.stringify({ rating: rating, feedback: surveyText.value })
      }).then(function () {
        closeSurvey();
        // Only worth saying if they're staying -- if they were closing the
        // chat, the panel has already gone.
        if (panel.classList.contains("open")) {
          addMessage("Thank you - your feedback has been recorded.", "bot");
        }
      });
    };
    skipBtn.onclick = closeSurvey;
  }

  /* Have they had a real conversation, and not been asked already? */
  function surveyDue() {
    return !surveyShown && !surveyDone && turns >= SURVEY_MIN_TURNS;
  }

  function showSurvey() {
    if (!surveyDue()) { return false; }
    clearTimeout(idleTimer);
    surveyShown = true;
    stopAudio();                       // don't talk over the questionnaire
    survey.classList.add("show");
    return true;
  }

  /* Restarted on every exchange. Only fires if the customer then goes quiet,
     which is the other honest signal that they're finished. */
  function armIdleTimer() {
    clearTimeout(idleTimer);
    if (!surveyDue()) { return; }
    idleTimer = setTimeout(function () {
      if (panel.classList.contains("open")) { showSurvey(); }
    }, SURVEY_IDLE_MS);
  }

  /* ---------------- Wiring ---------------- */

  launcher.onclick = function () {
    panel.classList.toggle("open");
    if (panel.classList.contains("open")) { input.focus(); }
  };
  /* Closing the chat is the clearest "I'm done" there is, so that's when we
     ask. The panel is held open just long enough to show the questionnaire;
     answering or skipping then closes it for real. */
  closeBtn.onclick = function () {
    if (surveyDue()) {
      closeAfterSurvey = true;
      showSurvey();
      return;
    }
    panel.classList.remove("open");
    stopAudio();
  };
  sendBtn.onclick = function () { send(); };
  input.addEventListener("keydown", function (e) {
    armIdleTimer();          // typing means they're still mid-conversation
    if (e.key === "Enter") { e.preventDefault(); send(); }
  });

  function setSpeak(on) {
    speakReplies = on;
    speakBtn.classList.toggle("muted", !on);
    speakBtn.setAttribute("aria-pressed", on ? "true" : "false");
    var label = on ? "Mute spoken replies" : "Turn on spoken replies";
    speakBtn.title = label;
    speakBtn.setAttribute("aria-label", label);
    if (!on) { stopAudio(); }
  }

  speakBtn.onclick = function () { setSpeak(!speakReplies); };

  /* Global helper: any button on the site can call aceAsk("...") to open
     the widget and send a question. Used by the hero, product pages and footer. */
  window.aceAsk = function (text) {
    panel.classList.add("open");
    setTimeout(function () { send(text, "text"); }, 260);
  };

  body.addEventListener("click", function (e) {
    if (e.target.classList.contains("ace-chip")) { send(e.target.textContent, "text"); }
  });
})();
