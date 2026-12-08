"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import {
  BarChart3,
  FileSearch,
  FileStack,
  GitCompareArrows,
  LayoutDashboard,
  Menu,
  MessageSquareText,
  Network,
  Scale,
  Settings,
  X,
} from "lucide-react";
import { api, type SystemInfo } from "@/lib/api";
import { ThemeToggle } from "./ThemeToggle";
import { cx } from "./ui";

const NAV = [
  { group: null, items: [{ href: "/", label: "Overview", icon: LayoutDashboard }] },
  {
    group: "Ask and check",
    items: [
      { href: "/assistant", label: "Assistant", icon: MessageSquareText },
      { href: "/scenarios", label: "Scenario simulator", icon: Scale },
    ],
  },
  {
    group: "Analyze",
    items: [
      { href: "/conflicts", label: "Conflicts and versions", icon: GitCompareArrows },
      { href: "/relationships", label: "Relationships", icon: Network },
      { href: "/evidence", label: "Evidence explorer", icon: FileSearch },
    ],
  },
  { group: "Library", items: [{ href: "/documents", label: "Documents", icon: FileStack }] },
  {
    group: "System",
    items: [
      { href: "/evaluation", label: "Evaluation", icon: BarChart3 },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

function Mark() {
  // Two clause bars joined by a trace: the product's idea in one glyph.
  return (
    <svg viewBox="0 0 24 24" className="size-6" aria-hidden>
      <rect x="3" y="4" width="11" height="3" rx="1" className="fill-ink" />
      <rect x="10" y="17" width="11" height="3" rx="1" className="fill-accent" />
      <path d="M8.5 7v5.5h7V17" fill="none" strokeWidth="1.6" className="stroke-ink-3" />
    </svg>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [system, setSystem] = useState<SystemInfo | null>(null);
  useEffect(() => {
    api.system().then(setSystem).catch(() => setSystem(null));
  }, []);
  useEffect(() => setOpen(false), [pathname]);

  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-5 px-3 py-4">
      {NAV.map((section, i) => (
        <div key={i}>
          {section.group && <p className="mb-1 px-2 text-xs font-medium text-ink-3">{section.group}</p>}
          <ul className="flex flex-col gap-0.5">
            {section.items.map(({ href, label, icon: Icon }) => {
              const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
              return (
                <li key={href}>
                  <Link
                    href={href}
                    aria-current={active ? "page" : undefined}
                    className={cx(
                      "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm",
                      active ? "bg-surface-2 font-medium text-ink" : "text-ink-2 hover:bg-surface-2/70 hover:text-ink",
                    )}
                  >
                    <Icon className={cx("size-4", active ? "text-accent" : "text-ink-3")} aria-hidden />
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[232px_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-surface focus:p-2">
        Skip to content
      </a>
      <aside className="hidden border-r border-rule bg-surface lg:block">
        <div className="sticky top-0 flex h-screen flex-col">
          <Link href="/" className="flex items-center gap-2 border-b border-rule px-5 py-4">
            <Mark />
            <span className="text-[1.05rem] font-semibold tracking-tight">RuleTrace</span>
          </Link>
          <div className="flex-1 overflow-y-auto">{nav}</div>
          <p className="border-t border-rule px-5 py-3 text-xs leading-relaxed text-ink-3">
            Decision support from your documents. Not legal advice.
          </p>
        </div>
      </aside>

      <div className="min-w-0">
        <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-rule bg-canvas/90 px-4 py-2.5 backdrop-blur lg:px-8">
          <button className="rounded-md p-2 text-ink-2 lg:hidden" onClick={() => setOpen(true)} aria-label="Open navigation">
            <Menu className="size-5" />
          </button>
          <div className="flex-1" />
          {system && (
            <Link
              href="/settings"
              className={cx(
                "hidden items-center gap-2 rounded-md px-2.5 py-1 text-xs sm:flex",
                system.sends_data_externally ? "bg-review-soft text-review" : "text-ink-3 hover:bg-surface-2",
              )}
              title={system.privacy_notice}
            >
              <span className={cx("size-1.5 rounded-full", system.sends_data_externally ? "bg-review" : "bg-ok")} />
              {system.llm_provider === "extractive" ? "Offline mode, no LLM" : system.sends_data_externally ? `External LLM: ${system.llm_model}` : `Local LLM: ${system.llm_model}`}
            </Link>
          )}
          <ThemeToggle />
        </header>

        {open && (
          <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
            <div className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} />
            <div className="absolute inset-y-0 left-0 w-64 overflow-y-auto bg-surface shadow-xl">
              <div className="flex items-center justify-between border-b border-rule px-4 py-3">
                <span className="flex items-center gap-2 font-semibold"><Mark /> RuleTrace</span>
                <button onClick={() => setOpen(false)} aria-label="Close navigation" className="p-1"><X className="size-5" /></button>
              </div>
              {nav}
            </div>
          </div>
        )}

        <main id="main" className="mx-auto max-w-[1240px] px-4 py-7 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
