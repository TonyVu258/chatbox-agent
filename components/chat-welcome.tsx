'use client'

import { Sparkles, Code, FileText, Lightbulb, Globe } from "lucide-react";
import { cn } from "@/lib/utils";

interface SuggestionCard {
  icon: React.ReactNode;
  title: string;
  prompt: string;
}

interface ChatWelcomeProps {
  onSuggestionClick: (prompt: string) => void;
}

const suggestions: SuggestionCard[] = [
  {
    icon: <Code className="h-5 w-5" />,
    title: "Write code",
    prompt:
      "Help me write a React component that displays a countdown timer with pause and reset functionality",
  },
  {
    icon: <FileText className="h-5 w-5" />,
    title: "Explain concepts",
    prompt: "Explain quantum computing in simple terms that a beginner could understand",
  },
  {
    icon: <Lightbulb className="h-5 w-5" />,
    title: "Brainstorm ideas",
    prompt: "Give me 10 creative startup ideas in the AI/ML space that could be built in 2024",
  },
  {
    icon: <Globe className="h-5 w-5" />,
    title: "Learn languages",
    prompt: "Teach me 5 useful Japanese phrases for traveling with pronunciation guides",
  },
];

export function ChatWelcome({ onSuggestionClick }: ChatWelcomeProps) {
  return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] px-4 py-12">
      <div className="relative mb-8">
        <div className="absolute -inset-4 bg-primary/20 rounded-full blur-2xl animate-pulse-glow" />
        <div className="relative flex items-center justify-center w-20 h-20 rounded-2xl bg-gradient-to-br from-primary/30 to-accent/30 border border-primary/30 backdrop-blur-sm">
          <Sparkles className="h-10 w-10 text-primary" />
        </div>
      </div>

      <h1 className="text-3xl md:text-4xl font-bold text-foreground mb-3 text-center text-balance">
        Hello, I&apos;m Astral Ascent AI
      </h1>
      <p className="text-muted-foreground text-center max-w-md mb-12 text-balance">
        Your intelligent AI assistant. Ask me anything or try one of the suggestions below.
      </p>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 w-full max-w-2xl">
        {suggestions.map((suggestion, index) => (
          <button
            key={index}
            onClick={() => onSuggestionClick(suggestion.prompt)}
            className={cn(
              "group flex items-start gap-3 p-4 rounded-xl text-left transition-all duration-300",
              "bg-card/40 hover:bg-card/70 backdrop-blur-sm",
              "border border-border/50 hover:border-primary/30",
              "hover:shadow-lg hover:shadow-primary/5"
            )}
          >
            <div className="flex-shrink-0 flex items-center justify-center w-10 h-10 rounded-lg bg-primary/10 text-primary group-hover:bg-primary/20 transition-colors">
              {suggestion.icon}
            </div>
            <div className="flex-1 min-w-0">
              <h3 className="font-medium text-foreground mb-1">{suggestion.title}</h3>
              <p className="text-sm text-muted-foreground line-clamp-2">{suggestion.prompt}</p>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

