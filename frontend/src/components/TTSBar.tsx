import { useState, useRef, useCallback, useEffect } from "react";
import { Play, Square } from "lucide-react";

interface TTSBarProps {
  text: string;
  enabled: boolean;
}

export function TTSBar({ text, enabled }: TTSBarProps) {
  const [isPlaying, setIsPlaying] = useState(false);
  const [isSupported, setIsSupported] = useState<boolean | null>(null);
  const synthRef = useRef<SpeechSynthesis | null>(null);
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      setIsSupported(true);
      synthRef.current = window.speechSynthesis;
    } else {
      setIsSupported(false);
    }
  }, []);

  useEffect(() => {
    return () => {
      if (synthRef.current) {
        synthRef.current.cancel();
      }
    };
  }, []);

  const speak = useCallback(() => {
    if (!enabled || !isSupported || !synthRef.current || !text) return;
    synthRef.current.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-US";
    utterance.rate = 1;
    utterance.pitch = 1;
    utterance.onstart = () => setIsPlaying(true);
    utterance.onend = () => setIsPlaying(false);
    utterance.onerror = () => setIsPlaying(false);
    utteranceRef.current = utterance;
    synthRef.current.speak(utterance);
  }, [text, enabled, isSupported]);

  const stop = useCallback(() => {
    if (synthRef.current) {
      synthRef.current.cancel();
    }
    setIsPlaying(false);
  }, []);

  if (isSupported === false) {
    return null;
  }

  return (
    <div className="flex items-center gap-2 bg-cc-surface border-cc-border rounded-lg p-2">
      <button
        onClick={isPlaying ? stop : speak}
        disabled={!enabled || !text}
        className={`p-2 rounded transition-colors ${
          isPlaying
            ? "bg-cc-danger text-white"
            : "bg-cc-surface text-cc-text hover:bg-cc-surface-hover"
        }`}
        title={isPlaying ? "Stop playback" : "Play response aloud"}
        aria-label={isPlaying ? "Stop playback" : "Play response aloud"}
      >
        {isPlaying ? (
          <Square size={20} />
        ) : (
          <Play size={20} />
        )}
      </button>
      <span className="text-xs text-cc-text-secondary">
        AI voice
      </span>
    </div>
  );
}
