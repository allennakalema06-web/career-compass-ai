import { useEffect, useState } from "react";
import { CheckCircle2 } from "lucide-react";

interface CopyToastProps {
  message: string;
  visible: boolean;
  onClose: () => void;
}

export function CopyToast({ message, visible, onClose }: CopyToastProps) {
  const [timer, setTimer] = useState<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (visible) {
      setTimer(setTimeout(() => onClose(), 2500));
    }
    return () => {
      if (timer) clearTimeout(timer);
    };
  }, [visible, onClose]);

  if (!visible) return null;

  return (
    <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-50 flex items-center gap-2 px-4 py-2.5 rounded-xl border-cc-border bg-cc-surface text-cc-text shadow-lg">
      <CheckCircle2 size={20} className="flex-shrink-0 text-cc-accent" />
      <span className="text-sm font-medium">{message}</span>
    </div>
  );
}
