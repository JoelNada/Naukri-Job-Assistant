/**
 * The small pictures the emails use, drawn from the app's own icons (lucide) and turned into PNG files,
 * because mail apps do not show SVG. The app attaches them to each email, so nothing loads from the web.
 */
import { Resvg } from "@resvg/resvg-js";
import { ArrowRight, ArrowUpRight, BookOpen, Calendar, Check, Clock, ExternalLink, FileText, Lock, Mail, Play, Rocket, Search, SkipForward, Sparkle, Target, TrendingUp, TriangleAlert, X, Zap, type LucideIcon } from "lucide-react";
import { renderToStaticMarkup } from "react-dom/server";
import { color } from "./theme";

type Picture = { width: number; height: number; svg: string };

/** An icon on an optional round or rounded-square background. */
function icon(Icon: LucideIcon, stroke: string, size: number, bg?: string, shape: "circle" | "square" = "circle", iconSize = size * 0.5, fill = "none"): Picture {
  const glyph = renderToStaticMarkup(<Icon size={iconSize} color={stroke} strokeWidth={2.2} fill={fill} />);
  const offset = (size - iconSize) / 2;
  const back = bg ? (shape === "circle" ? `<circle cx="${size / 2}" cy="${size / 2}" r="${size / 2}" fill="${bg}"/>` : `<rect width="${size}" height="${size}" rx="${size * 0.22}" fill="${bg}"/>`) : "";
  return { width: size, height: size, svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}">${back}<g transform="translate(${offset} ${offset})">${glyph}</g></svg>` };
}

const logoPaths = (fill: string, check: string, ink: string) => `
  <path d="M17 16v-2.5a3.5 3.5 0 0 1 3.5-3.5h5a3.5 3.5 0 0 1 3.5 3.5V16" stroke="${fill}" stroke-width="3.5" fill="none"/>
  <rect x="7" y="15.5" width="32" height="23" rx="5" fill="${fill}"/>
  <path d="m15.5 26 7.5 7.5L41.5 14" stroke="${ink}" stroke-width="10" stroke-linejoin="round" stroke-linecap="round" fill="none"/>
  <path d="m15.5 26 7.5 7.5L41.5 14" stroke="${check}" stroke-width="4.5" stroke-linejoin="round" stroke-linecap="round" fill="none"/>`;

export const PICTURES: Record<string, Picture> = {
  "step-resume": icon(FileText, color.brand, 56, color.brandTint, "square"),
  "step-search": icon(Search, color.brand, 56, color.brandTint, "square"),
  "step-run": icon(Play, color.brand, 56, color.brandTint, "square"),
  lock: icon(Lock, color.brand, 48),
  "perk-time": icon(Zap, color.brand, 40, undefined, "circle", 36),
  "perk-match": icon(Target, color.brand, 40, undefined, "circle", 36),
  "perk-mail": icon(Mail, color.brand, 40, undefined, "circle", 36),
  "stat-applied": icon(Check, color.brand, 48, color.brandTint),
  "stat-action": icon(Clock, color.marigoldInk, 48, color.marigoldTint),
  "stat-skipped": icon(SkipForward, color.soft, 48, color.muteTint),
  "stat-failed": icon(X, color.brick, 48, color.brickTint),
  "sec-applied": icon(Check, "#ffffff", 40, color.brand),
  "sec-attention": icon(TriangleAlert, color.marigoldInk, 40, undefined, "circle", 36),
  "sec-portal": icon(ExternalLink, color.sky, 40, undefined, "circle", 34),
  trend: icon(TrendingUp, color.brand, 40, undefined, "circle", 36),
  calendar: icon(Calendar, "#cfe3db", 32, undefined, "circle", 28),
  "arrow-white": icon(ArrowRight, "#ffffff", 32, undefined, "circle", 30),
  "arrow-out": icon(ArrowUpRight, color.ink, 28, undefined, "circle", 26),
  guide: icon(BookOpen, color.brand, 32, undefined, "circle", 30),
  update: icon(Sparkle, color.marigoldInk, 40, color.marigoldTint),
  rocket: {
    width: 240,
    height: 200,
    svg: `<svg xmlns="http://www.w3.org/2000/svg" width="240" height="200">
      <ellipse cx="96" cy="170" rx="70" ry="22" fill="#ffffff" opacity=".9"/><ellipse cx="60" cy="160" rx="34" ry="22" fill="#ffffff"/><ellipse cx="130" cy="158" rx="30" ry="20" fill="#eef5f1"/>
      <g transform="translate(70 18) rotate(0)">${renderToStaticMarkup(<Rocket size={140} color="#ffffff" strokeWidth={1.6} fill={color.brandTint} />)}</g>
      <g transform="translate(196 30)">${renderToStaticMarkup(<Sparkle size={22} color={color.marigold} fill={color.marigold} />)}</g>
      <g transform="translate(40 26)">${renderToStaticMarkup(<Sparkle size={16} color={color.marigold} fill={color.marigold} />)}</g>
      <g transform="translate(214 96)">${renderToStaticMarkup(<Sparkle size={14} color={color.marigold} fill={color.marigold} />)}</g>
    </svg>`,
  },
  watermark: { width: 200, height: 200, svg: `<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 48 48">${logoPaths("#1d5a49", "#2a6b58", "#123f33")}</svg>` },
  wave: { width: 1200, height: 60, svg: `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="60"><path d="M0 0H1200V18C900 70 300 70 0 18Z" fill="${color.brandDeep}"/></svg>` },
};

/** PNG bytes at twice the shown size, so they stay sharp on phone screens. */
export function png(name: string): Buffer {
  const pic = PICTURES[name];
  return new Resvg(pic.svg, { fitTo: { mode: "width", value: pic.width * 2 } }).render().asPng();
}

/** Where an email finds a picture: an attachment (cid:) in the real email, inline data in previews. */
export let pictureSource = (name: string) => `cid:${name}`;
export function usePreviewPictures(logo: Buffer) {
  pictureSource = (name: string) => `data:image/png;base64,${(name === "logo" ? logo : png(name)).toString("base64")}`;
}
export const pic = (name: string) => pictureSource(name);
export const size = (name: string) => ({ width: String(PICTURES[name].width), height: String(PICTURES[name].height) });
