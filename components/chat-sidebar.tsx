'use client'

import { useState } from "react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  MessageSquare,
  Plus,
  Search,
  Settings,
  Trash2,
  Menu,
  X,
  Sparkles,
} from "lucide-react";

export interface ChatHistory {
  id: string;
  title: string;
  timestamp: Date;
  preview: string;
}

interface ChatSidebarProps {
  isOpen: boolean;
  onToggle: () => void;
  chatHistory: ChatHistory[];
  currentChatId: string | null;
  onSelectChat: (id: string) => void;
  onNewChat: () => void;
  onDeleteChat: (id: string) => void;
}

export function ChatSidebar({
  isOpen,
  onToggle,
  chatHistory,
  currentChatId,
  onSelectChat,
  onNewChat,
  onDeleteChat,
}: ChatSidebarProps) {
  const [searchQuery, setSearchQuery] = useState("");
  const [hoveredChatId, setHoveredChatId] = useState<string | null>(null);

  const filteredHistory = chatHistory.filter(
    (chat) =>
      chat.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
      chat.preview.toLowerCase().includes(searchQuery.toLowerCase())
  );

  const groupedHistory = groupChatsByDate(filteredHistory);

  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 bg-black/60 backdrop-blur-sm z-40 lg:hidden"
          onClick={onToggle}
          aria-hidden="true"
        />
      )}

      <Button
        variant="ghost"
        size="icon"
        className="fixed top-4 left-4 z-50 lg:hidden bg-card/50 backdrop-blur-md border border-border/50 hover:bg-card/80"
        onClick={onToggle}
        aria-label={isOpen ? "Close sidebar" : "Open sidebar"}
      >
        {isOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
      </Button>

      <aside
        className={cn(
          "fixed top-0 left-0 z-50 h-full w-72 flex flex-col",
          "bg-sidebar/80 backdrop-blur-xl border-r border-sidebar-border/50",
          "transform transition-transform duration-300 ease-out",
          isOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div className="flex items-center gap-3 p-4 border-b border-sidebar-border/50">
          <div className="flex items-center justify-center w-9 h-9 rounded-lg bg-primary/20 text-primary">
            <Sparkles className="h-5 w-5" />
          </div>
          <div className="flex-1">
            <h1 className="text-lg font-semibold text-sidebar-foreground">
              Astral Ascent AI
            </h1>
            <p className="text-xs text-muted-foreground">Intelligent Assistant</p>
          </div>
          <Button
            variant="ghost"
            size="icon"
            onClick={onToggle}
            aria-label="Close sidebar"
          >
            <X className="h-5 w-5" />
          </Button>
        </div>

        <div className="p-3">
          <Button
            onClick={onNewChat}
            className="w-full gap-2 bg-primary/20 hover:bg-primary/30 text-primary-foreground border border-primary/30"
          >
            <Plus className="h-4 w-4" />
            New Chat
          </Button>
        </div>

        <div className="px-3 pb-2">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
            <input
              type="text"
              placeholder="Search conversations..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-3 py-2 text-sm bg-sidebar-accent/50 border border-sidebar-border/50 rounded-lg text-sidebar-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/50"
            />
          </div>
        </div>

        <ScrollArea className="flex-1 px-2">
          <div className="space-y-4 py-2">
            {Object.entries(groupedHistory).map(([dateGroup, chats]) => (
              <div key={dateGroup}>
                <h3 className="px-2 py-1.5 text-xs font-medium text-muted-foreground uppercase tracking-wider">
                  {dateGroup}
                </h3>
                <div className="space-y-1">
                  {chats.map((chat) => (
                    <button
                      key={chat.id}
                      onClick={() => onSelectChat(chat.id)}
                      onMouseEnter={() => setHoveredChatId(chat.id)}
                      onMouseLeave={() => setHoveredChatId(null)}
                      className={cn(
                        "w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-left transition-all duration-200",
                        "hover:bg-sidebar-accent/80",
                        currentChatId === chat.id
                          ? "bg-sidebar-accent border border-sidebar-border/50"
                          : "border border-transparent"
                      )}
                    >
                      <MessageSquare className="h-4 w-4 text-muted-foreground flex-shrink-0" />
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium text-sidebar-foreground truncate">
                          {chat.title}
                        </p>
                        <p className="text-xs text-muted-foreground truncate">
                          {chat.preview}
                        </p>
                      </div>
                      {hoveredChatId === chat.id && (
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-6 w-6 opacity-60 hover:opacity-100 hover:text-destructive"
                          onClick={(e) => {
                            e.stopPropagation();
                            onDeleteChat(chat.id);
                          }}
                          aria-label="Delete chat"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            ))}

            {filteredHistory.length === 0 && (
              <div className="text-center py-8">
                <MessageSquare className="h-10 w-10 mx-auto text-muted-foreground/50 mb-3" />
                <p className="text-sm text-muted-foreground">
                  {searchQuery ? "No conversations found" : "No conversations yet"}
                </p>
              </div>
            )}
          </div>
        </ScrollArea>

        <div className="p-3 border-t border-sidebar-border/50">
          <Button
            variant="ghost"
            className="w-full justify-start gap-2 text-muted-foreground hover:text-sidebar-foreground"
          >
            <Settings className="h-4 w-4" />
            Settings
          </Button>
        </div>
      </aside>
    </>
  );
}

function groupChatsByDate(chats: ChatHistory[]): Record<string, ChatHistory[]> {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const yesterday = new Date(today.getTime() - 24 * 60 * 60 * 1000);
  const lastWeek = new Date(today.getTime() - 7 * 24 * 60 * 60 * 1000);

  const groups: Record<string, ChatHistory[]> = {};

  chats.forEach((chat) => {
    const chatDate = new Date(chat.timestamp);
    let group: string;

    if (chatDate >= today) group = "Today";
    else if (chatDate >= yesterday) group = "Yesterday";
    else if (chatDate >= lastWeek) group = "Last 7 Days";
    else group = "Older";

    if (!groups[group]) groups[group] = [];
    groups[group].push(chat);
  });

  return groups;
}

