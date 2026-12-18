import ReactMarkdown, { type Components, defaultUrlTransform } from "react-markdown";

/**
 * Renders model-written Markdown without letting it reach other servers.
 * Images are shown as their alt text only: an image URL is fetched as soon as the page shows it,
 * which could leak the proposal to whoever managed to put that link into the text.
 * Links keep only http(s) and mailto addresses and open in a new tab without a referrer.
 */
const SAFE_LINK = /^(https?:|mailto:)/i;

export function safeUrl(url: string): string {
  const cleaned = defaultUrlTransform(url);
  return SAFE_LINK.test(cleaned) ? cleaned : "";
}

const components: Components = {
  a: ({ href, children }) =>
    href ? <a href={href} target="_blank" rel="noopener noreferrer nofollow">{children}</a> : <span>{children}</span>,
  img: ({ alt }) => (alt ? <span className="markdown-image">[{alt}]</span> : null),
};

export function SafeMarkdown({ children }: { children: string }) {
  return (
    <ReactMarkdown urlTransform={safeUrl} components={components}>
      {children}
    </ReactMarkdown>
  );
}
