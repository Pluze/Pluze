"""Draw a theme-aware profile banner."""

from html import escape


PALETTES = {
    "light": ("#edf5fb", "#f6f8ff", "#0c203c", "#405873", "#cfdfed", "#ffffff", "#087c9b", "#6a58b1"),
    "dark": ("#101c2e", "#161a35", "#eff6ff", "#a8bad3", "#283c56", "#15243b", "#68d4ea", "#a795f1"),
}


def banner(name, login, metrics, theme):
    start, end, ink, muted, edge, tile, teal, violet = PALETTES[theme]
    name_size = min(55, 630 // max(len(name), 1))
    title = escape(name)
    handle = escape(login)
    cards = []
    for index, (caption, value) in enumerate(metrics):
        x = 36 + 278 * index
        accent = (teal, violet, teal)[index]
        cards.append(f"""
    <rect x="{x}" y="162" width="252" height="75" rx="12" fill="{tile}" stroke="{edge}"/>
    <path d="M{x + 1} 183v33" stroke="{accent}" stroke-width="3" stroke-linecap="round"/>
    <text x="{x + 16}" y="208" font-size="30" font-weight="700" fill="{ink}">{value:,}</text>
    <text x="{x + 228}" y="205" font-size="16" text-anchor="end" fill="{muted}">{escape(caption)}</text>""")
    card_markup = "".join(cards).lstrip("\n")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 266" role="img" aria-labelledby="title">
  <title id="title">{title}'s public GitHub profile</title>
  <defs>
    <linearGradient id="surface" x2="1" y2="1">
      <stop stop-color="{start}"/><stop offset="1" stop-color="{end}"/>
    </linearGradient>
    <linearGradient id="signal">
      <stop stop-color="{teal}"/><stop offset="1" stop-color="{violet}"/>
    </linearGradient>
    <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">
      <path d="M24 0H0V24" fill="none" stroke="{edge}" stroke-width="1"/>
    </pattern>
    <clipPath id="panel"><rect width="880" height="266" rx="22"/></clipPath>
  </defs>
  <g clip-path="url(#panel)" font-family="Inter, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif">
    <rect width="880" height="266" fill="url(#surface)"/>
    <rect x="465" width="415" height="137" fill="url(#grid)" opacity=".65"/>
    <path d="M500 104H844 M500 68H844" stroke="{edge}" stroke-dasharray="3 6"/>
    <path d="M500 93 C529 93 540 92 559 90 S589 105 607 93 S627 48 645 57 S657 115 672 107 S691 70 704 75 S721 99 738 92 S765 92 786 91 S816 87 844 89"
      fill="none" stroke="url(#signal)" stroke-width="3" stroke-linecap="round"/>
    <circle cx="645" cy="57" r="4" fill="{teal}"/>
    <circle cx="844" cy="89" r="4" fill="{violet}"/>
    <text x="36" y="62" font-family="SFMono-Regular, Consolas, monospace" font-size="18" fill="{teal}">@{handle}</text>
    <text x="36" y="119" font-size="{name_size}" font-weight="750" letter-spacing="-1.4" fill="{ink}">{title}</text>
{card_markup}
  </g>
  <rect x=".5" y=".5" width="879" height="265" rx="21.5" fill="none" stroke="{edge}"/>
</svg>
"""
