import { Highlight, type Language, type PrismTheme } from "prism-react-renderer";
import { Download, WrapText } from "lucide-react";
import { useState } from "react";
import { cn } from "@/lib/cn";
import { Button } from "./button";
import { CopyButton } from "./copy-button";

const LANGUAGES: Record<string, Language> = {
  py: "python",
  json: "json",
  md: "markdown",
  yaml: "yaml",
  yml: "yaml",
  sh: "bash",
  toml: "toml" as Language,
  txt: "text" as Language,
};

/**
 * Colours come from the `--color-code-*` tokens, so the viewer follows the theme: GitHub's light
 * and dark palettes, every token colour ≥ 4.5:1 on the surface (WCAG AA; axe in both themes).
 */
const THEME: PrismTheme = {
  plain: { color: "var(--color-code)", backgroundColor: "transparent" },
  styles: [
    {
      types: ["comment", "prolog", "doctype", "cdata"],
      style: { color: "var(--color-code-comment)", fontStyle: "italic" },
    },
    { types: ["punctuation", "operator"], style: { color: "var(--color-code-comment)" } },
    {
      types: ["keyword", "selector", "important", "atrule"],
      style: { color: "var(--color-code-keyword)" },
    },
    {
      types: ["string", "char", "attr-value", "regex", "url"],
      style: { color: "var(--color-code-string)" },
    },
    {
      types: ["number", "boolean", "constant", "symbol"],
      style: { color: "var(--color-code-number)" },
    },
    {
      types: ["function", "class-name", "property"],
      style: { color: "var(--color-code-function)" },
    },
    {
      types: ["builtin", "variable", "tag", "attr-name"],
      style: { color: "var(--color-code-builtin)" },
    },
    { types: ["deleted"], style: { color: "var(--color-code-deleted)" } },
    { types: ["inserted"], style: { color: "var(--color-code-inserted)" } },
  ],
};

export function languageOf(name: string): Language {
  return LANGUAGES[name.split(".").at(-1)?.toLowerCase() ?? ""] ?? ("text" as Language);
}

/**
 * Read-only code. The highlighter returns tokens that are rendered as React text nodes, so the
 * file can never inject HTML (frontend rule: untrusted text is text).
 */
export function CodeViewer({ name, code }: { name: string; code: string }) {
  const [wrap, setWrap] = useState(false);
  const download = () => {
    const url = URL.createObjectURL(new Blob([code], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = name.split("/").at(-1) ?? "file.txt";
    link.click();
    URL.revokeObjectURL(url);
  };
  return (
    <div
      className="min-w-0 overflow-hidden rounded-lg border border-line bg-surface shadow-sm"
      data-testid="code-viewer"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-raised px-3 py-1.5">
        <span className="inline-flex items-center gap-2 font-mono text-xs text-ink-soft">
          <span
            aria-hidden
            className="size-1.5 rounded-full bg-accent shadow-[0_0_6px_var(--color-glow)]"
          />
          {name}
        </span>
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="sm" aria-pressed={wrap} onClick={() => setWrap(!wrap)}>
            <WrapText aria-hidden />
            Wrap
          </Button>
          <CopyButton text={code} />
          <Button variant="ghost" size="sm" onClick={download}>
            <Download aria-hidden />
            Download
          </Button>
        </div>
      </div>
      <Highlight code={code.replace(/\n$/, "")} language={languageOf(name)} theme={THEME}>
        {({ tokens, getLineProps, getTokenProps }) => (
          <pre
            className={cn(
              "max-h-[70vh] overflow-auto py-3 font-mono text-[12.5px] leading-[1.6]",
              wrap ? "whitespace-pre-wrap break-words" : "whitespace-pre",
            )}
            // A scrollable region must be reachable by keyboard (WCAG 2.1.1, axe
            // scrollable-region-focusable), so it takes focus although it is not a control.
            // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
            tabIndex={0}
            role="region"
            aria-label={`Contents of ${name}`}
            // The file itself is content, not interface copy: the plain-language check skips it.
            data-technical="true"
          >
            <code className="table w-full">
              {tokens.map((line, i) => {
                const {
                  key: _lineKey,
                  className: lineClass,
                  ...lineProps
                } = getLineProps({ line });
                void _lineKey;
                return (
                  <span
                    key={i}
                    className={cn(
                      "group/line table-row transition-colors hover:bg-a-50",
                      lineClass,
                    )}
                    {...lineProps}
                  >
                    <span
                      aria-hidden
                      className="table-cell w-[1%] border-r border-line pr-3 pl-3 text-right text-faint select-none group-hover/line:text-accent"
                    >
                      {i + 1}
                    </span>
                    <span className="table-cell pr-4 pl-4">
                      {line.map((token, j) => {
                        const { key: _tokenKey, ...tokenProps } = getTokenProps({ token });
                        void _tokenKey;
                        return <span key={j} {...tokenProps} />;
                      })}
                    </span>
                  </span>
                );
              })}
            </code>
          </pre>
        )}
      </Highlight>
    </div>
  );
}
