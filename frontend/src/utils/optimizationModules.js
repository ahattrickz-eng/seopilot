import {
  AppWindow,
  BadgeCheck,
  Bot,
  BrainCircuit,
  Cpu,
  MapPin,
  MessageCircleQuestion,
  Mic,
  MousePointerClick,
  Network,
  Search,
  Share2,
  Video,
  Wrench,
} from "lucide-react";

/** The optimization modules, in dashboard order. ids match the backend. */
export const OPTIMIZATION_MODULES = [
  { id: "seo", no: 1, short: "SEO", name: "Search Engine Optimization", icon: Search },
  { id: "geo", no: 2, short: "GEO", name: "Generative Engine Optimization", icon: Bot },
  { id: "aeo", no: 3, short: "AEO", name: "Answer Engine Optimization", icon: MessageCircleQuestion },
  { id: "aio", no: 4, short: "AIO", name: "Artificial Intelligence Optimization", icon: Cpu },
  { id: "llmo", no: 5, short: "LLMO", name: "Large Language Model Optimization", icon: BrainCircuit },
  { id: "sxo", no: 6, short: "SXO", name: "Search Experience Optimization", icon: MousePointerClick },
  { id: "local", no: 7, short: "Local SEO (LSO)", name: "Local Search Optimization", icon: MapPin },
  { id: "technical", no: 8, short: "Technical SEO", name: "Technical Search Optimization", icon: Wrench },
  { id: "entity", no: 9, short: "Entity SEO", name: "Entity Search Optimization", icon: Network },
  { id: "aso", no: 10, short: "ASO", name: "App Store Optimization", icon: AppWindow },
  { id: "vso", no: 11, short: "VSO", name: "Voice Search Optimization", icon: Mic },
  { id: "veo", no: 12, short: "VEO", name: "Video Engine Optimization", icon: Video },
  { id: "smo", no: 13, short: "SMO", name: "Social Media Optimization", icon: Share2 },
  { id: "eeat", no: 14, short: "E-E-A-T", name: "Experience, Expertise, Authoritativeness, Trust", icon: BadgeCheck },
];

export const MODULE_IDS = OPTIMIZATION_MODULES.map((m) => m.id);

export const findModule = (id) => OPTIMIZATION_MODULES.find((m) => m.id === id);

export function scoreTone(score) {
  if (score == null) return "#64748b";
  if (score >= 85) return "#16a34a";
  if (score >= 65) return "#5856e8";
  if (score >= 45) return "#d97706";
  return "#dc2626";
}

const STORAGE_KEY = "seo_audit_modules_v2";
// Choices saved before VSO, VEO, SMO and E-E-A-T existed
const OLD_STORAGE_KEY = "seo_audit_modules";
const OLD_MODULE_COUNT = 10;

export function loadSavedModules() {
  try {
    let saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
    if (!saved) {
      saved = JSON.parse(localStorage.getItem(OLD_STORAGE_KEY) || "null");
      // "Everything" back then still means everything now
      if (Array.isArray(saved) && saved.length >= OLD_MODULE_COUNT) saved = null;
    }
    const valid = Array.isArray(saved) ? saved.filter((id) => MODULE_IDS.includes(id)) : [];
    return valid.length ? valid : [...MODULE_IDS];
  } catch {
    return [...MODULE_IDS];
  }
}

export function saveModules(ids) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(ids));
}
