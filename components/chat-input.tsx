'use client'

import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Send, Paperclip, Mic, StopCircle, Sparkles } from "lucide-react";

interface ChatInputProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  isLoading: boolean;
  onStop?: () => void;
  placeholder?: string;
}

export function ChatInput({
  value,
  onChange,
  onSubmit,
  isLoading,
  onStop,
  placeholder = "Ask Astral Ascent AI anything...",
}: ChatInputProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const wasLoadingRef = useRef(false);

  useEffect(() => {
    if (!textareaRef.current) return;
    textareaRef.current.style.height = "auto";
    textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 200)}px`;
  }, [value]);

  useEffect(() => {
    if (wasLoadingRef.current && !isLoading) {
      textareaRef.current?.focus({ preventScroll: true });
    }
    wasLoadingRef.current = isLoading;
  }, [isLoading]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (value.trim() && !isLoading) onSubmit();
    }
  };

  return (
    <div className="relative">
      <div className="absolute -inset-0.5 bg-gradient-to-r from-primary/50 via-accent/50 to-primary/50 rounded-2xl blur-lg opacity-30 animate-pulse-glow" />

      <div className="relative bg-card/60 backdrop-blur-xl border border-border/50 rounded-2xl shadow-2xl">
        <div className="flex items-end gap-2 p-3">
          <Button
            variant="ghost"
            size="icon"
            className="h-9 w-9 text-muted-foreground hover:text-foreground hover:bg-muted/50 flex-shrink-0"
            aria-label="Attach file"
          >
            <Paperclip className="h-5 w-5" />
          </Button>

          <div className="flex-1 relative">
            <textarea
              ref={textareaRef}
              value={value}
              onChange={(e) => onChange(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={placeholder}
              disabled={isLoading}
              rows={1}
              className={cn(
                "w-full resize-none bg-transparent text-foreground placeholder:text-muted-foreground",
                "focus:outline-none py-2 px-1",
                "text-base leading-relaxed",
                "max-h-[200px] overflow-y-auto",
                "scrollbar-thin scrollbar-thumb-border scrollbar-track-transparent"
              )}
            />
          </div>

          <div className="flex items-center gap-1 flex-shrink-0">
            <Button
              variant="ghost"
              size="icon"
              className="h-9 w-9 text-muted-foreground hover:text-foreground hover:bg-muted/50"
              aria-label="Voice input"
            >
              <Mic className="h-5 w-5" />
            </Button>

            {isLoading ? (
              <Button
                onClick={onStop}
                size="icon"
                className="h-9 w-9 bg-destructive/80 hover:bg-destructive text-destructive-foreground"
                aria-label="Stop generating"
              >
                <StopCircle className="h-5 w-5" />
              </Button>
            ) : (
              <Button
                onClick={onSubmit}
                disabled={!value.trim()}
                size="icon"
                className={cn(
                  "h-9 w-9 transition-all duration-200",
                  value.trim()
                    ? "bg-primary hover:bg-primary/90 text-primary-foreground"
                    : "bg-muted text-muted-foreground"
                )}
                aria-label="Send message"
              >
                <Send className="h-4 w-4" />
              </Button>
            )}
          </div>
        </div>

        <div className="flex items-center justify-between px-4 py-2 border-t border-border/30">
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <Sparkles className="h-3.5 w-3.5 text-primary" />
            <span>Ollama</span>
          </div>
          <span className="text-xs text-muted-foreground">
            Press{" "}
            <kbd className="px-1.5 py-0.5 rounded bg-muted/50 font-mono text-[10px]">
              Enter
            </kbd>{" "}
            to send
          </span>
        </div>
      </div>
    </div>
  );
}

