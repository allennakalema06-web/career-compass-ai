import { useState, useRef, useCallback, useEffect } from "react";
import { Mic, MicOff, StopCircle } from "lucide-react";

interface VoiceRecorderProps {
  onTranscriptReady: (transcript: string) => void;
  onError: (message: string) => void;
  disabled?: boolean;
}

export function VoiceRecorder({ onTranscriptReady, onError, disabled }: VoiceRecorderProps) {
  const [isRecording, setIsRecording] = useState(false);
  const [isSupported, setIsSupported] = useState<boolean | null>(null);
  const [duration, setDuration] = useState(0);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const timerRef = useRef<number | null>(null);
  const recognitionRef = useRef<any>(null);
  const finalTranscriptRef = useRef("");

  // Initialise SpeechRecognition once on mount so the microphone can actually be used.
  useEffect(() => {
    const SpeechRecognition =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (SpeechRecognition) {
      setIsSupported(true);
      recognitionRef.current = new SpeechRecognition();
      recognitionRef.current.continuous = true;
      recognitionRef.current.interimResults = true;
      recognitionRef.current.lang = "en-US";

      recognitionRef.current.onresult = (event: any) => {
        let transcript = "";
        for (let i = event.resultIndex; i < event.results.length; i++) {
          transcript += event.results[i][0].transcript;
        }
        finalTranscriptRef.current = transcript;
      };

      recognitionRef.current.onerror = (event: any) => {
        console.error("Speech recognition error", event.error);
        if (event.error === "not-allowed") {
          onError("Microphone permission denied. Please allow microphone access.");
          setIsRecording(false);
        } else if (event.error === "no-speech") {
          // Silence - not an error
        } else {
          onError(`Speech recognition error: ${event.error}`);
        }
      };

      recognitionRef.current.onend = () => {
        // Recognition ended naturally; if still recording, try to restart
        if (isRecording) {
          try {
            recognitionRef.current.start();
          } catch {
            // ignore
          }
        }
      };
    } else {
      setIsSupported(false);
    }
  }, [onError]);

  const startRecording = useCallback(async () => {
    if (disabled || !isSupported) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaRecorderRef.current = new MediaRecorder(stream);

      mediaRecorderRef.current.ondataavailable = () => {
        // We rely on SpeechRecognition for transcription, not the audio blob
      };

      mediaRecorderRef.current.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
      };

      mediaRecorderRef.current.start();
      setIsRecording(true);
      setDuration(0);
      finalTranscriptRef.current = "";
      timerRef.current = window.setInterval(() => {
        setDuration((d) => d + 1);
      }, 1000);

      try {
        recognitionRef.current?.start();
      } catch {
        // ignore
      }
    } catch (err) {
      onError(
        err instanceof Error ? err.message : "Unable to access microphone"
      );
    }
  }, [disabled, isSupported, onError]);

  const stopRecording = useCallback(() => {
    setIsRecording(false);
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    mediaRecorderRef.current?.stop();
    recognitionRef.current?.stop();

    // Fire transcript ready callback with the final recognized text
    const transcript = finalTranscriptRef.current.trim();
    if (transcript) {
      onTranscriptReady(transcript);
    }
  }, [onTranscriptReady]);

  // Release microphone tracks when the component unmounts while recording.
  useEffect(() => {
    return () => {
      if (isRecording) {
        mediaRecorderRef.current?.stop();
        recognitionRef.current?.stop();
      }
    };
  }, [isRecording]);

  const formatDuration = (s: number) => {
    const m = Math.floor(s / 60);
    const sec = s % 60;
    return `${m}:${sec.toString().padStart(2, "0")}`;
  };

  if (isSupported === false) {
    return (
      <button
        onClick={() => onError("Speech recognition is not supported in this browser.")}
        disabled={disabled}
        className="p-2.5 rounded text-cc-text-secondary hover:text-cc-text"
        title="Voice input not supported"
        aria-label="Voice input not supported"
      >
        <MicOff size={20} />
      </button>
    );
  }

  return (
    <button
      onClick={isRecording ? stopRecording : startRecording}
      disabled={disabled}
      className={`p-2.5 rounded transition-all ${
        isRecording
          ? "bg-cc-danger/10 text-cc-danger animate-pulse"
          : "bg-cc-surface border-cc-border text-cc-text hover:bg-cc-surface-hover"
      }`}
      title={isRecording ? "Stop recording" : "Start voice recording"}
      aria-label={isRecording ? "Stop recording" : "Start voice recording"}
      aria-pressed={isRecording}
    >
      {isRecording ? (
        <>
          <StopCircle size={20} className="animate-pulse" />
          <span className="ml-1 text-xs text-cc-danger">
            Recording {formatDuration(duration)}
          </span>
        </>
      ) : (
        <Mic size={20} />
      )}
    </button>
  );
}
