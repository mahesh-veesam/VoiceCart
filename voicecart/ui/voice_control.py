"""Inline Streamlit v2 component for pause-ended speech input and auto-listen turns."""

import streamlit as st


_VOICE_COMPONENT = st.components.v2.component(
    "voicecart_voice_control",
    html="""
<div class="wrap">
  <button id="voice" type="button" aria-pressed="false" aria-label="Voice assistant status">Listening…</button>
  <div id="status" class="status" aria-live="polite">Voice assistant is starting.</div>
  <button id="end" class="end" type="button" hidden>Pause conversation</button>
  <audio id="speech" preload="auto"></audio>
</div>
""",
    css="""
:host { display: block; color: var(--st-text-color, #202124); font-family: var(--st-font, system-ui, sans-serif); }
.wrap { display: grid; justify-items: center; gap: 10px; padding: 8px; }
button { min-width: 100px; min-height: 100px; border: 0; border-radius: 50%; background: var(--st-primary-color, #146c54); color: white; font-size: 16px; font-weight: 700; cursor: pointer; box-shadow: 0 6px 18px #0002; }
button[aria-pressed="true"] { background: #a43d32; }
button:focus-visible { outline: 4px solid #f2be22; outline-offset: 4px; }
.status { min-height: 22px; text-align: center; font-size: 14px; }
.end { min-width: auto; min-height: 40px; border-radius: 8px; padding: 8px 18px; background: #42464d; font-size: 14px; }
""",
    js="""
const instances = new WeakMap();

function createInstance(parentElement, setTriggerValue) {
  const instance = {
    args: {},
    recognition: null,
    lastSpeechId: null,
    lastGreetingId: null,
    userStarted: false,
    listening: false,
    greetingPlaying: false,
    waitingForReply: false,
    gotResult: false,
    finalTranscript: "",
    interimTranscript: "",
    recognitionError: "",
    greetingStarted: false,
    permissionBlocked: false,
    audioPlaying: false,
    lastSpeechSpeed: null,
    resumeTimer: null,
  };
  instance.button = parentElement.querySelector("#voice");
  instance.endButton = parentElement.querySelector("#end");
  instance.status = parentElement.querySelector("#status");
  instance.audio = parentElement.querySelector("#speech");
  instance.resumeListeningAfterSpeech = () => {
    if (instance.resumeTimer) window.clearTimeout(instance.resumeTimer);
    instance.resumeTimer = window.setTimeout(() => {
      instance.resumeTimer = null;
      if (instance.args.active && !instance.waitingForReply) instance.listen();
    }, 1400);
  };
  instance.emit = (action, details = {}) => {
    setTriggerValue("event", { action, eventId: Date.now(), ...details });
  };
  instance.stopRecognition = () => {
    if (instance.resumeTimer) {
      window.clearTimeout(instance.resumeTimer);
      instance.resumeTimer = null;
    }
    if (instance.recognition) {
      try { instance.recognition.stop(); } catch (_) {}
    }
    instance.recognition = null;
    instance.listening = false;
  };
  instance.listen = () => {
    if (!instance.args.active || instance.listening || instance.permissionBlocked) return;
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      instance.status.textContent = "Voice recognition is unavailable in this browser. You can type below.";
      return;
    }
    const recognition = new SpeechRecognition();
    instance.recognition = recognition;
    recognition.lang = ({ en: "en-IN", te: "te-IN", hi: "hi-IN" })[instance.args.language] || "en-IN";
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;
    instance.gotResult = false;
    instance.finalTranscript = "";
    instance.interimTranscript = "";
    instance.recognitionError = "";
    instance.firstResultAt = null;
    recognition.onstart = () => {
      instance.listenStartedAt = performance.now();
      instance.listening = true;
      instance.status.textContent = instance.args.listeningText;
    };
    recognition.onresult = (event) => {
      if (instance.firstResultAt === null) instance.firstResultAt = performance.now();
      let interimTranscript = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        const text = result?.[0]?.transcript?.trim();
        if (!text) continue;
        if (result.isFinal) {
          instance.finalTranscript = [instance.finalTranscript, text].filter(Boolean).join(" ");
        } else {
          interimTranscript += `${text} `;
        }
      }
      instance.interimTranscript = interimTranscript.trim();
      const visibleTranscript = [instance.finalTranscript, interimTranscript.trim()].filter(Boolean).join(" ");
      if (visibleTranscript) {
        instance.gotResult = true;
        const recognitionLabel = {
          en: "Recognizing: ",
          te: "గుర్తించిన మాటలు: ",
          hi: "पहचाने गए शब्द: ",
        }[instance.args.language] || "Recognizing: ";
        instance.status.textContent = `${recognitionLabel}${visibleTranscript}`;
      }
    };
    recognition.onerror = (event) => {
      instance.recognitionError = event.error || "unknown";
      instance.listening = false;
      if (event.error !== "no-speech" && event.error !== "aborted") instance.permissionBlocked = true;
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        instance.permissionBlocked = true;
        instance.status.textContent = "Microphone access is blocked. Allow microphone access or type your request.";
      } else if (event.error === "network") {
        instance.status.textContent = "Speech recognition needs a working internet connection. Please try again or type your request.";
      } else if (event.error !== "no-speech" && event.error !== "aborted") {
        instance.status.textContent = "I could not understand that. Please try again or type your request.";
      }
      if (event.error !== "no-speech" && event.error !== "aborted") instance.emit("speech_error");
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        instance.button.textContent = "Enable microphone";
        instance.button.setAttribute("aria-label", "Retry microphone access");
      }
    };
    recognition.onend = () => {
      instance.listening = false;
      if (instance.recognition === recognition) instance.recognition = null;
      if (instance.args.active && instance.userStarted && !instance.waitingForReply) {
        const transcript = instance.finalTranscript.trim() || instance.interimTranscript.trim();
        if (transcript) {
          instance.userStarted = true;
          instance.waitingForReply = true;
          instance.emit("transcript", {
            text: transcript,
            recognitionDurationMs: Math.round(performance.now() - (instance.listenStartedAt || performance.now())),
            firstResultMs: instance.firstResultAt === null
              ? null
              : Math.round(instance.firstResultAt - instance.listenStartedAt),
          });
        } else if (instance.recognitionError === "no-speech" || !instance.recognitionError) {
          instance.status.textContent = "I did not hear speech. Please try again.";
          window.setTimeout(() => instance.listen(), 900);
        } else if (instance.recognitionError === "aborted") {
          instance.status.textContent = instance.args.readyText;
        }
      }
    };
    try { recognition.start(); }
    catch (_) {
      instance.listening = false;
      instance.permissionBlocked = true;
      instance.status.textContent = "Voice input could not start. Select Retry voice input or type your request.";
      instance.button.textContent = "Retry voice input";
      instance.button.setAttribute("aria-label", "Retry voice input");
    }
  };

  instance.playGreeting = () => {
    const greetingId = instance.args.greetingId;
    if (!instance.args.active || instance.greetingPlaying || !instance.args.greetingAudio || greetingId === instance.lastGreetingId) return false;
    instance.lastGreetingId = greetingId;
    instance.greetingPlaying = true;
    instance.audioPlaying = true;
    instance.stopRecognition();
    instance.status.textContent = instance.args.greetingText;
    instance.audio.src = instance.args.greetingAudio;
    instance.audio.playbackRate = Number(instance.args.speechSpeed) || 1;
    instance.audio.onended = () => {
      instance.greetingPlaying = false;
      instance.audioPlaying = false;
      instance.resumeListeningAfterSpeech();
    };
    instance.audio.play().catch(() => {
      instance.greetingPlaying = false;
      instance.audioPlaying = false;
      instance.resumeListeningAfterSpeech();
    });
    return true;
  };

  instance.button.addEventListener("click", () => {
    if (instance.args.processing) return;
    if (instance.args.active) {
      if (instance.audioPlaying) return;
      if (!instance.listening && !instance.recognition && !instance.greetingPlaying) {
        instance.permissionBlocked = false;
        instance.listen();
      } else {
        instance.userStarted = false;
        instance.waitingForReply = false;
        instance.stopRecognition();
        instance.emit("pause");
      }
    } else {
      instance.emit("start");
    }
  });
  instance.endButton.addEventListener("click", () => {
    instance.userStarted = false;
    instance.stopRecognition();
    instance.audio.pause();
    instance.audioPlaying = false;
    instance.emit("end");
  });
  return instance;
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  let instance = instances.get(parentElement);
  if (!instance) {
    instance = createInstance(parentElement, setTriggerValue);
    instances.set(parentElement, instance);
  }
  instance.args = data || {};
  const args = instance.args;
  const speechSpeed = Number(args.speechSpeed) || 1;
  if (instance.lastSpeechSpeed !== null && speechSpeed !== instance.lastSpeechSpeed && !instance.audio.paused) {
    // Apply a slider change to audio that is already playing, not only the next reply.
    instance.audio.playbackRate = speechSpeed;
  }
  instance.lastSpeechSpeed = speechSpeed;
  const isProcessing = Boolean(args.processing);
  instance.button.textContent = isProcessing
    ? (args.processingText || "Processing…")
    : (instance.permissionBlocked ? "Retry voice input" : (args.active ? "Listening…" : "Resume"));
  instance.button.disabled = isProcessing;
  instance.button.setAttribute("aria-pressed", args.active ? "true" : "false");
  instance.button.setAttribute("aria-busy", isProcessing ? "true" : "false");
  instance.button.setAttribute("aria-label", isProcessing ? args.processingText : (instance.permissionBlocked ? "Retry voice input" : (args.active ? args.pauseLabel : args.resumeLabel)));
  instance.endButton.hidden = !args.active;
  instance.endButton.disabled = isProcessing;

  if (isProcessing) {
    instance.stopRecognition();
    instance.status.textContent = args.processingText || "Processing your request…";
  } else if (!args.active) {
    instance.stopRecognition();
    instance.userStarted = false;
    instance.status.textContent = "Voice is paused. Select Resume listening to continue.";
  } else {
    if (!instance.userStarted) instance.userStarted = true;
    if (args.speechId !== instance.lastSpeechId) {
      const firstRender = instance.lastSpeechId === null;
      instance.lastSpeechId = args.speechId;
      if (!firstRender) {
        instance.waitingForReply = false;
        instance.stopRecognition();
        if (args.speechAudio) {
          instance.status.textContent = args.speakingText;
          instance.audioPlaying = true;
          instance.audio.src = args.speechAudio;
          instance.audio.playbackRate = Number(args.speechSpeed) || 1;
          instance.audio.onended = () => {
            instance.audioPlaying = false;
            instance.resumeListeningAfterSpeech();
          };
          instance.audio.play().catch(() => {
            instance.audioPlaying = false;
            instance.status.textContent = args.readyText;
            instance.resumeListeningAfterSpeech();
          });
        } else {
          instance.status.textContent = args.readyText;
          instance.listen();
        }
      } else if (!instance.playGreeting() && !instance.permissionBlocked) {
        instance.listen();
      }
    } else if (instance.playGreeting()) {
      // The greeting finishes before speech recognition starts.
    } else if (!instance.greetingPlaying && !instance.waitingForReply && !instance.listening && !instance.recognition && !instance.permissionBlocked) {
      instance.listen();
    }
  }

  return () => {
    instance.stopRecognition();
    instance.audio.pause();
  };
}
""",
)


def voice_control(*, key: str, **data):
    """Mount the voice control and return its one-shot event payload, if any."""
    result = _VOICE_COMPONENT(
        data=data,
        key=key,
        on_event_change=lambda: None,
    )
    return result.event
