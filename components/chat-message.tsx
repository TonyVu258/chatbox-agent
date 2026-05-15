'use client'

import { useState } from "react";
import { cn } from "@/lib/utils";
import { Bot, User, Copy, Check } from "lucide-react";
import { Button } from "@/components/ui/button";

export type ChatUIMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
};

interface ChatMessageProps {
  message: ChatUIMessage;
}

export function ChatMessage({ message }: ChatMessageProps) {
  const [copied, setCopied] = useState(false);
  const isAssistant = message.role === "assistant";
  const text = message.content ?? "";

  const handleCopy = async () => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div
      className={cn(
        "group flex px-4 py-6",
        isAssistant ? "justify-start bg-card/30" : "justify-end bg-transparent"
      )}
    >
      <div
        className={cn(
          "flex max-w-3xl w-full gap-4",
          isAssistant ? "flex-row" : "flex-row-reverse"
        )}
      >
        <div
          className={cn(
            "flex-shrink-0 flex items-center justify-center w-8 h-8 rounded-lg",
            isAssistant ? "bg-primary/20 text-primary" : "bg-accent/20 text-accent"
          )}
        >
          {isAssistant ? <Bot className="h-5 w-5" /> : <User className="h-5 w-5" />}
        </div>

        <div className={cn("space-y-2 overflow-hidden", isAssistant ? "text-left" : "text-right")}>
          <div
            className={cn(
              "flex items-center gap-2",
              isAssistant ? "justify-start" : "justify-end"
            )}
          >
          <span className="text-sm font-medium text-foreground">
            {isAssistant ? "AAA" : "You"}
          </span>
          </div>

          <div
            className={cn(
              "inline-block rounded-2xl px-4 py-3 leading-relaxed whitespace-pre-wrap break-words",
              "text-foreground/90",
              isAssistant ? "bg-card/50" : "bg-primary/20"
            )}
          >
            {text}
          </div>

          {isAssistant && text && (
            <div
              className={cn(
                "flex items-center gap-2 opacity-0 group-hover:opacity-100 transition-opacity",
                isAssistant ? "justify-start" : "justify-end"
              )}
            >
              <Button
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-xs text-muted-foreground hover:text-foreground"
                onClick={handleCopy}
              >
                {copied ? (
                  <>
                    <Check className="h-3.5 w-3.5 mr-1" />
                    Copied
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5 mr-1" />
                    Copy
                  </>
                )}
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function ChatMessageSkeleton() {
  return (
    <div className="flex gap-4 px-4 py-6 bg-card/30 animate-pulse">
      <div className="flex-shrink-0 w-8 h-8 rounded-lg bg-primary/20" />
      <div className="flex-1 space-y-3">
        <div className="h-4 w-16 rounded bg-muted/50" />
        <div className="space-y-2">
          <div className="h-4 w-full rounded bg-muted/30" />
          <div className="h-4 w-4/5 rounded bg-muted/30" />
          <div className="h-4 w-3/5 rounded bg-muted/30" />
        </div>
      </div>
    </div>
  );
}

