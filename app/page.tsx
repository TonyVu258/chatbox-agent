"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { GalaxyBackground } from "@/components/galaxy-background";
import { ChatSidebar, type ChatHistory } from "@/components/chat-sidebar";
import { ChatMessage, ChatMessageSkeleton, type ChatUIMessage } from "@/components/chat-message";
import { ChatInput } from "@/components/chat-input";
import { ChatWelcome } from "@/components/chat-welcome";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Menu } from "lucide-react";
import { Button } from "@/components/ui/button";

function uid() {
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export default function ChatPage() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [input, setInput] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [messages, setMessages] = useState<ChatUIMessage[]>([]);
  const [chatHistory, setChatHistory] = useState<ChatHistory[]>([]);
  const [currentChatId, setCurrentChatId] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messages, scrollToBottom]);

  const appendToAssistant = (delta: string) => {
    if (!delta) return;
    setMessages((prev) => {
      if (prev.length === 0) return prev;
      const next = [...prev];
      const last = next[next.length - 1];
      if (last?.role !== "assistant") return prev;
      next[next.length - 1] = { ...last, content: (last.content ?? "") + delta };
      return next;
    });
  };

  const replaceAssistant = (content: string) => {
    setMessages((prev) => {
      if (prev.length === 0) return prev;
      const next = [...prev];
      const last = next[next.length - 1];
      if (last?.role !== "assistant") return prev;
      next[next.length - 1] = { ...last, content };
      return next;
    });
  };

  const handleSubmit = async () => {
    const text = input.trim();
    if (!text || isSending) return;

    setIsSending(true);
    setInput("");

    const userId = uid();
    const assistantId = uid();

    setMessages((prev) => [
      ...prev,
      { id: userId, role: "user", content: text },
      { id: assistantId, role: "assistant", content: "" },
    ]);

    // Create a new "chat" entry the first time we send in an empty thread
    if (!currentChatId && messages.length === 0) {
      const newChatId = Date.now().toString();
      setCurrentChatId(newChatId);
      setChatHistory((prev) => [
        {
          id: newChatId,
          title: text.slice(0, 40) + (text.length > 40 ? "..." : ""),
          timestamp: new Date(),
          preview: text,
        },
        ...prev,
      ]);
    }

    const res = await fetch("/api/agent", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text }),
    });

    try {
      if (!res.ok) {
        const errText = await res.text().catch(() => "");
        replaceAssistant(errText || `Upstream error (${res.status})`);
        return;
      }
      if (!res.body) {
        replaceAssistant("No response body.");
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const parts = buffer.split("\n\n");
        buffer = parts.pop() ?? "";

        for (const frame of parts) {
          const lines = frame.split("\n");
          let eventName = "message";
          let dataLine = "";

          for (const rawLine of lines) {
            const line = rawLine.trimEnd();
            if (line.startsWith("event:")) eventName = line.slice("event:".length).trim();
            else if (line.startsWith("data:")) dataLine = line.slice("data:".length).trim();
          }

          if (!dataLine) continue;

          let payload: unknown;
          try {
            payload = JSON.parse(dataLine) as unknown;
          } catch {
            continue;
          }

          if (eventName === "token") {
            const delta =
              typeof payload === "object" &&
              payload !== null &&
              "text" in payload &&
              typeof (payload as any).text === "string"
                ? String((payload as any).text)
                : "";
            appendToAssistant(delta);
          } else if (eventName === "final") {
            const reply =
              typeof payload === "object" &&
              payload !== null &&
              "reply" in payload &&
              typeof (payload as any).reply === "string"
                ? String((payload as any).reply)
                : "";
            if (reply) replaceAssistant(reply);
          } else if (eventName === "error") {
            const msg =
              typeof payload === "object" &&
              payload !== null &&
              "message" in payload &&
              typeof (payload as any).message === "string"
                ? String((payload as any).message)
                : "Unknown error";
            replaceAssistant(`Error: ${msg}`);
          }
        }
      }

      setMessages((prev) => {
        const next = [...prev];
        const last = next[next.length - 1];
        if (last?.role === "assistant" && !last.content) {
          next[next.length - 1] = { ...last, content: "(no reply)" };
        }
        return next;
      });
    } finally {
      setIsSending(false);
    }
  };

  const handleSuggestionClick = (prompt: string) => setInput(prompt);

  const handleNewChat = () => {
    setCurrentChatId(null);
    setInput("");
    setMessages([]);
  };

  const handleSelectChat = (id: string) => {
    setCurrentChatId(id);
    setSidebarOpen(false);
    // For now we don't persist threads; this is UI-only.
  };

  const handleDeleteChat = (id: string) => {
    setChatHistory((prev) => prev.filter((chat) => chat.id !== id));
    if (currentChatId === id) setCurrentChatId(null);
  };

  return (
    <div className="flex h-screen overflow-hidden relative">
      <GalaxyBackground />

      <ChatSidebar
        isOpen={sidebarOpen}
        onToggle={() => setSidebarOpen(!sidebarOpen)}
        chatHistory={chatHistory}
        currentChatId={currentChatId}
        onSelectChat={handleSelectChat}
        onNewChat={handleNewChat}
        onDeleteChat={handleDeleteChat}
      />

      <main className="flex-1 flex flex-col min-w-0 min-h-0 relative z-0">
        <header className="flex items-center gap-4 px-4 py-3 border-b border-border/30 bg-background/30 backdrop-blur-md">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setSidebarOpen((v) => !v)}
            aria-label={sidebarOpen ? "Close sidebar" : "Open sidebar"}
          >
            <Menu className="h-5 w-5" />
          </Button>
          <div className="flex-1">
            <h2 className="text-sm font-medium text-foreground">
              {currentChatId
                ? chatHistory.find((c) => c.id === currentChatId)?.title || "New Chat"
                : "New Chat"}
            </h2>
            <p className="text-xs text-muted-foreground">
              {messages.length > 0 ? `${messages.length} messages` : "Start a conversation"}
            </p>
          </div>
        </header>

        <ScrollArea className="flex-1 min-h-0">
          <div className="max-w-4xl mx-auto h-full">
            {messages.length === 0 ? (
              <ChatWelcome onSuggestionClick={handleSuggestionClick} />
            ) : (
              <div className="divide-y divide-border/20">
                {messages.map((message) => (
                  <ChatMessage key={message.id} message={message} />
                ))}
                {isSending && messages[messages.length - 1]?.role === "user" && (
                  <ChatMessageSkeleton />
                )}
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
        </ScrollArea>

        <div className="p-4 pb-6 bg-gradient-to-t from-background via-background/80 to-transparent">
          <div className="max-w-4xl mx-auto">
            <ChatInput
              value={input}
              onChange={setInput}
              onSubmit={() => void handleSubmit()}
              isLoading={isSending}
            />
            <p className="text-xs text-center text-muted-foreground mt-3">
              AAA can make mistakes. Consider checking important information.
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}