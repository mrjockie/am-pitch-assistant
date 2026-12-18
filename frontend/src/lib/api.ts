// Typed client for the FastAPI backend. All calls go to same-origin /api/* (proxied by next.config.ts).

export type Role = "admin" | "am" | "manager";

export interface User {
  id: string;
  email: string;
  name: string;
  role: Role;
  active: boolean;
  created_at: string;
}

export type VersionStatus = "uploaded" | "processing" | "ready" | "failed";

export interface TagSuggestion {
  product_name?: string | null;
  category?: string | null;
  industries?: string[];
  personas?: string[];
  use_cases?: string[];
  summary?: string | null;
  language?: string | null;
  error?: string;
}

export interface Version {
  id: string;
  version_no: number;
  version_label: string | null;
  filename: string;
  mime: string;
  status: VersionStatus;
  error: string | null;
  is_current: boolean;
  valid_until: string | null;
  language: string | null;
  page_count: number | null;
  image_count: number | null;
  suggested_tags: TagSuggestion | null;
  created_at: string;
  archived_at: string | null;
  chunk_count: number;
  expired: boolean;
}

export interface Toolkit {
  id: string;
  product_name: string;
  category: string | null;
  industries: string[];
  personas: string[];
  use_cases: string[];
  owner: string | null;
  tags_confirmed: boolean;
  retired: boolean;
  created_at: string;
  updated_at: string;
  current_version: Version | null;
  latest_version: Version | null;
  searchable: boolean;
}

export interface ToolkitDetail extends Toolkit {
  versions: Version[];
}

export interface ChunkLocation {
  kind: "page" | "slide" | "sheet" | "section";
  number: number | null;
  sheet: string | null;
  section_title: string | null;
}

export interface Chunk {
  id: string;
  ordinal: number;
  text: string;
  location: ChunkLocation;
}

export interface Slide {
  id: string;
  slide_no: number;
  title: string | null;
  has_image: boolean;
}

export interface Hit {
  chunk_id: string;
  text: string;
  location: ChunkLocation;
  toolkit_id: string;
  product_name: string;
  toolkit_version_id: string;
  version_no: number;
  filename: string;
  score: number;
  vector_rank: number | null;
  text_rank: number | null;
  citation: string;
}

export interface AskResult {
  answer_found: boolean;
  answer: string;
  citations: Hit[];
  passages: Hit[];
  dropped_citations: string[];
}

export interface GlossaryTerm {
  id: string;
  term_en: string;
  term_id: string;
  keep_as_is: boolean;
  notes: string | null;
  updated_at: string;
}

export interface TemplateLayout {
  index: number;
  name: string;
  placeholders: { idx: number; type: string; name: string }[];
}

export interface DeckTemplate {
  id: string;
  name: string;
  layouts: TemplateLayout[];
  is_default: boolean;
  created_at: string;
}

export interface Job {
  id: string;
  type: string;
  status: "queued" | "running" | "succeeded" | "failed";
  progress: number;
  message: string | null;
  error: string | null;
  payload: Record<string, unknown>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface LLMCall {
  id: string;
  project_id: string | null;
  job_id: string | null;
  prompt_name: string;
  prompt_version: string;
  model: string;
  status: string;
  error: string | null;
  tokens_in: number | null;
  tokens_out: number | null;
  latency_ms: number | null;
  created_at: string;
}

export interface LLMCallDetail extends LLMCall {
  request_redacted: { system?: string; user?: string };
  response_redacted: Record<string, unknown> | null;
}

export interface SystemInfo {
  llm_provider: string;
  llm_model_strong: string;
  llm_model_fast: string;
  embeddings_provider: string;
  embeddings_url: string | null;
  libreoffice: boolean;
  prompts: { name: string; version: string; tier: string; description: string }[];
}

// ---------- pitch projects (Phase 2)
export type ProjectStatus = "draft" | "researching" | "research_failed" | "awaiting_confirmation" | "confirmed";
export type Decision = "pending" | "relevant" | "served" | "not_relevant";

export interface Citation {
  chunk_id: string;
  toolkit_version_id: string;
  version_no: number;
  filename: string;
  location: ChunkLocation;
  label: string;
  excerpt: string;
}

export interface Mapping {
  id: string;
  toolkit_id: string;
  product_name: string;
  rationale: string | null;
  fit: "strong" | "partial";
  citations: Citation[];
  origin: "ai" | "am";
  selected: boolean;
}

export interface Problem {
  id: string;
  statement: string;
  original_statement: string | null;
  evidence: string | null;
  source_ids: string[];
  category: "client_specific" | "industry_wide";
  persona_relevance: string | null;
  confidence: "high" | "medium" | "low";
  origin: "ai" | "am";
  decision: Decision;
  served_by: "telkomsel" | "competitor" | null;
  competitor_name: string | null;
  decision_reason: string | null;
  rank: number;
  mapping_status: "pending" | "mapping" | "done" | "failed";
  gap_note: string | null;
  mappings: Mapping[];
}

export interface Source {
  id: string;
  ordinal: number;
  url: string;
  title: string | null;
  publisher: string | null;
  page_age: string | null;
  retrieved_at: string;
}

export interface SourcedText {
  text: string;
  source_ids: string[];
}

export interface Research {
  client_overview?: SourcedText;
  client_industry?: string | null;
  industry_context?: SourcedText[];
  unknowns?: string[];
  dropped?: { statement: string; reason: string }[];
  prior_feedback_used?: number;
  new_problems?: number;
  researched_at?: string;
  warning?: string | null;
}

export interface Project {
  id: string;
  owner_id: string;
  owner_name: string | null;
  client_name: string;
  industry: string | null;
  persona: string | null;
  meeting_date: string | null;
  output_language: "id" | "en";
  pitch_length: number;
  status: ProjectStatus;
  created_at: string;
  updated_at: string;
  confirmed_at: string | null;
  problem_count: number;
  outcome: Outcome;
  outcome_reason: string | null;
  deal_value_idr: number | null;
  pitched_at: string | null;
  outcome_at: string | null;
}

export interface ProjectDetail extends Project {
  outcome_note: string | null;
  outcome_competitor: string | null;
  outcome_products: string[] | null;
  meeting_notes: string | null;
  research: Research | null;
  research_error: string | null;
  problems: Problem[];
  sources: Source[];
  blockers: string[];
  job: Job | null;
  can_edit: boolean;
}

export interface ProjectInput {
  client_name: string;
  industry?: string | null;
  persona?: string | null;
  meeting_notes?: string | null;
  meeting_date?: string | null;
  output_language?: "id" | "en";
  pitch_length?: number;
  known_problems?: string[];
  start_research?: boolean;
}

export interface Snapshot {
  id: string;
  version_no: number;
  reason: string;
  created_at: string;
  created_by: string | null;
}

// ---------- pitch drafts (Phase 3)
export interface DraftSlide {
  section: "main" | "appendix";
  kind: string;
  title: string;
  subtitle?: string | null;
  bullets: string[];
  notes: string;
  problem_ids: string[];
  passage_ids: string[];
  source_ids: string[];
  image_asset_id?: string;
}

export interface Passage {
  chunk_id: string;
  toolkit_id: string;
  product_name: string;
  label: string;
  text: string;
}

export interface ScriptSection {
  slide_no: number;
  title: string;
  minutes: number;
  talk_track: string;
  transition: string | null;
}

export interface Objection {
  objection: string;
  response: string;
  passage_ids: string[];
}

export interface PitchScript {
  opening: string;
  sections: ScriptSection[];
  discovery_questions: string[];
  objections: Objection[];
  closing: string;
}

export interface Solution {
  name: string;
  headline: string;
  summary: string;
  components: { product_name: string; role: string; problem_ids: string[]; passage_ids: string[] }[];
  how_it_fits_together: string;
  implementation: { name: string; duration: string | null; activities: string[]; passage_ids: string[] }[];
  outcomes: { text: string; problem_ids: string[]; passage_ids: string[]; is_assumption: boolean }[];
  assumptions: string[];
  gaps: { problem_id: string; note: string }[];
  next_steps: string[];
}

export interface DraftSummary {
  id: string;
  version_no: number;
  language: "id" | "en";
  reason: string;
  created_at: string;
  warning_count: number;
}

export interface Draft extends DraftSummary {
  solution: Solution;
  slides: DraftSlide[];
  script: PitchScript;
  warnings: string[];
  passages: Record<string, Passage>;
  sources: Record<string, { url: string; title: string | null; publisher: string | null; retrieved_at: string }>;
  problems: { qid: string; statement: string }[];
  outdated: boolean;
  template_name: string | null;
  is_current: boolean;
}

export type ScriptPart = "opening" | "closing" | "discovery_questions" | "objections";

// ---------- learning & management (Phase 5)
export type Outcome = "open" | "pitched" | "won" | "lost" | "no_decision";
export const OUTCOME_LABELS: Record<Outcome, string> = {
  open: "Open",
  pitched: "Pitched, waiting",
  won: "Won",
  lost: "Lost",
  no_decision: "No decision",
};

export interface OutcomeInput {
  outcome: Outcome;
  reason?: string | null;
  note?: string | null;
  competitor?: string | null;
  deal_value_idr?: number | null;
  pitched_at?: string | null;
}

export type FeedbackTarget = "research" | "solution" | "deck" | "script";

export interface OutputFeedback {
  id: string;
  project_id: string;
  draft_id: string | null;
  target: FeedbackTarget;
  rating: 1 | -1;
  comment: string | null;
  prompt_versions: Record<string, string>;
  user_id: string | null;
  created_at: string;
}

export interface Overview {
  days: number;
  scope: "am" | "all";
  funnel: { stage: string; count: number }[];
  outcomes: {
    won: number;
    lost: number;
    no_decision: number;
    open: number;
    win_rate: number | null;
    won_value_idr: number;
    lost_value_idr: number;
    open_value_idr: number;
  };
  per_am: {
    user_id: string;
    name: string;
    projects: number;
    confirmed: number;
    pitches: number;
    won: number;
    lost: number;
    won_value_idr: number;
    win_rate: number | null;
    signals_converted: number;
    last_activity: string | null;
  }[];
  per_product: { product: string; proposed: number; won: number; lost: number; won_value_idr: number; win_rate: number | null }[];
  loss_reasons: { reason: string; label: string; count: number }[];
  win_reasons: { reason: string; label: string; count: number }[];
  gaps: { count: number; items: { project_id: string; client: string; industry: string | null; statement: string; gap_note: string | null }[] };
  industries: { industry: string; count: number }[];
  radar: {
    signals: number;
    converted: number;
    conversion_rate: number | null;
    dismissed: number;
    won_from_radar: number;
    by_type: { type: string; found: number; converted: number }[];
  };
  usage: { weeks: { week: string; active_users: number; actions: number }[]; events: { event: string; count: number }[] };
  feedback: { target: FeedbackTarget; up: number; down: number; satisfaction: number | null }[];
  owners?: { id: string; name: string }[];
}

export interface PromptQuality {
  prompt: string;
  version: string;
  up: number;
  down: number;
  satisfaction: number | null;
  comments: string[];
  calls: number;
  errors: number;
  error_rate: number | null;
  avg_latency_ms: number | null;
  avg_tokens_out: number | null;
}

// ---------- opportunity radar (Phase 4)
export type SignalType = "tender" | "regulation" | "expansion" | "digital_initiative" | "news" | "hiring";
export type SignalStatus = "new" | "saved" | "dismissed" | "converted";
export const SIGNAL_TYPES: { value: SignalType; label: string }[] = [
  { value: "tender", label: "Tender / procurement" },
  { value: "regulation", label: "Regulation" },
  { value: "expansion", label: "Expansion" },
  { value: "digital_initiative", label: "Digital initiative" },
  { value: "news", label: "Business news" },
  { value: "hiring", label: "Hiring" },
];

export interface RadarRunSummary {
  found: number;
  new: number;
  duplicates: number;
  alerts: number;
  warnings: string[];
  connectors: Record<string, { sources?: number; signals?: number; error?: string }>;
  error: string | null;
}

export interface RadarSearch {
  id: string;
  owner_id: string;
  owner_name: string | null;
  name: string;
  mode: "client" | "discovery";
  client_name: string | null;
  keywords: string | null;
  industry: string | null;
  signal_types: SignalType[];
  schedule: "off" | "daily" | "weekly";
  alert_min_score: number;
  next_run_at: string | null;
  last_run_at: string | null;
  last_run_summary: RadarRunSummary | null;
  created_at: string;
  signal_count: number;
  new_count: number;
  top_score: number | null;
  can_edit: boolean;
  job: Job | null;
}

export interface RadarSearchInput {
  name?: string;
  mode: "client" | "discovery";
  client_name?: string;
  keywords?: string;
  industry?: string;
  signal_types: SignalType[];
  schedule: "off" | "daily" | "weekly";
  alert_min_score: number;
  run_now?: boolean;
}

export interface ScorePart {
  points: number;
  max: number;
  note: string;
}

export interface SignalProduct {
  toolkit_id: string;
  product_name: string;
  fit: "strong" | "partial";
  rationale: string | null;
  citations: Citation[];
}

export interface RadarSignal {
  id: string;
  search_id: string;
  url: string;
  source_title: string | null;
  publisher: string | null;
  connector: string;
  signal_type: SignalType;
  organization: string | null;
  title: string;
  summary: string | null;
  published_date: string | null;
  deadline: string | null;
  value_text: string | null;
  retrieved_at: string;
  score: number;
  score_breakdown: { fit: ScorePart; type: ScorePart; recency: ScorePart; deadline: ScorePart; closed: boolean };
  products: SignalProduct[];
  status: SignalStatus;
  project_id: string | null;
  created_at: string;
}

export interface AppNotification {
  id: string;
  kind: string;
  title: string;
  body: string | null;
  link: string | null;
  read_at: string | null;
  created_at: string;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(`/api${path}`, { ...init, headers, credentials: "same-origin" });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") msg = body.detail;
      else if (Array.isArray(body.detail)) msg = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* not JSON */
    }
    if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/")) {
      // Session expired mid-use: this module is outside React, so the router is not available here.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign("/login");
    }
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const json = (body: unknown) => JSON.stringify(body);

export const api = {
  // auth
  login: (email: string, password: string) => request<User>("/auth/login", { method: "POST", body: json({ email, password }) }),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  me: () => request<User>("/auth/me"),

  // users
  users: () => request<User[]>("/users"),
  createUser: (u: { email: string; name: string; password: string; role: Role }) =>
    request<User>("/users", { method: "POST", body: json(u) }),
  updateUser: (id: string, u: Partial<{ name: string; role: Role; active: boolean; password: string }>) =>
    request<User>(`/users/${id}`, { method: "PATCH", body: json(u) }),

  // toolkits
  toolkits: (includeRetired = false) => request<Toolkit[]>(`/toolkits?include_retired=${includeRetired}`),
  toolkit: (id: string) => request<ToolkitDetail>(`/toolkits/${id}`),
  upload: (form: FormData) => request<{ toolkit_id: string; version_id: string; job_id: string }>("/toolkits/upload", { method: "POST", body: form }),
  updateToolkit: (id: string, body: Partial<Toolkit>) => request<ToolkitDetail>(`/toolkits/${id}`, { method: "PATCH", body: json(body) }),
  updateVersion: (id: string, body: { version_label?: string; valid_until?: string | null; clear_valid_until?: boolean }) =>
    request<Version>(`/toolkits/versions/${id}`, { method: "PATCH", body: json(body) }),
  reprocess: (id: string) => request<{ job_id: string }>(`/toolkits/versions/${id}/reprocess`, { method: "POST" }),
  makeCurrent: (id: string) => request<Version>(`/toolkits/versions/${id}/make-current`, { method: "POST" }),
  chunks: (versionId: string) => request<Chunk[]>(`/toolkits/versions/${versionId}/chunks`),
  slides: (versionId: string) => request<Slide[]>(`/toolkits/versions/${versionId}/slides`),
  slideImageUrl: (assetId: string) => `/api/toolkits/slides/${assetId}/image`,
  downloadUrl: (versionId: string) => `/api/toolkits/versions/${versionId}/download`,

  // knowledge base
  search: (body: { query: string; toolkit_ids?: string[]; industries?: string[]; k?: number }) =>
    request<Hit[]>("/kb/search", { method: "POST", body: json(body) }),
  ask: (body: { query: string; toolkit_ids?: string[]; industries?: string[]; k?: number }) =>
    request<AskResult>("/kb/ask", { method: "POST", body: json(body) }),

  // glossary
  glossary: () => request<GlossaryTerm[]>("/glossary"),
  createTerm: (t: Omit<GlossaryTerm, "id" | "updated_at">) => request<GlossaryTerm>("/glossary", { method: "POST", body: json(t) }),
  updateTerm: (id: string, t: Omit<GlossaryTerm, "id" | "updated_at">) =>
    request<GlossaryTerm>(`/glossary/${id}`, { method: "PUT", body: json(t) }),
  deleteTerm: (id: string) => request<void>(`/glossary/${id}`, { method: "DELETE" }),
  importGlossary: (form: FormData) => request<{ created: number; updated: number }>("/glossary/import", { method: "POST", body: form }),
  glossaryExportUrl: "/api/glossary/export",

  // templates
  templates: () => request<DeckTemplate[]>("/templates"),
  uploadTemplate: (form: FormData) => request<DeckTemplate>("/templates", { method: "POST", body: form }),
  setDefaultTemplate: (id: string) => request<DeckTemplate>(`/templates/${id}/default`, { method: "POST" }),
  deleteTemplate: (id: string) => request<void>(`/templates/${id}`, { method: "DELETE" }),
  templateDownloadUrl: (id: string) => `/api/templates/${id}/download`,

  // pitch projects
  projects: (mine = false) => request<Project[]>(`/projects?mine=${mine}`),
  project: (id: string) => request<ProjectDetail>(`/projects/${id}`),
  createProject: (body: ProjectInput) => request<ProjectDetail>("/projects", { method: "POST", body: json(body) }),
  updateProject: (id: string, body: Partial<ProjectInput>) => request<ProjectDetail>(`/projects/${id}`, { method: "PATCH", body: json(body) }),
  deleteProject: (id: string) => request<void>(`/projects/${id}`, { method: "DELETE" }),
  startResearch: (id: string) => request<ProjectDetail>(`/projects/${id}/research`, { method: "POST" }),
  confirmProject: (id: string) => request<ProjectDetail>(`/projects/${id}/confirm`, { method: "POST" }),
  reopenProject: (id: string) => request<ProjectDetail>(`/projects/${id}/reopen`, { method: "POST" }),
  addProblem: (id: string, body: { statement: string; evidence?: string }) =>
    request<Problem>(`/projects/${id}/problems`, { method: "POST", body: json(body) }),
  updateProblem: (
    id: string,
    problemId: string,
    body: Partial<{ statement: string; decision: Decision; served_by: string | null; competitor_name: string | null; reason: string | null }>,
  ) => request<Problem>(`/projects/${id}/problems/${problemId}`, { method: "PATCH", body: json(body) }),
  deleteProblem: (id: string, problemId: string) => request<void>(`/projects/${id}/problems/${problemId}`, { method: "DELETE" }),
  reorderProblems: (id: string, order: string[]) => request<Problem[]>(`/projects/${id}/problems/reorder`, { method: "POST", body: json({ order }) }),
  remapProblem: (id: string, problemId: string) => request<Job>(`/projects/${id}/problems/${problemId}/remap`, { method: "POST" }),
  addMapping: (id: string, problemId: string, body: { toolkit_id: string; rationale?: string }) =>
    request<Mapping>(`/projects/${id}/problems/${problemId}/mappings`, { method: "POST", body: json(body) }),
  updateMapping: (id: string, mappingId: string, body: { selected?: boolean; rationale?: string }) =>
    request<Mapping>(`/projects/${id}/mappings/${mappingId}`, { method: "PATCH", body: json(body) }),
  deleteMapping: (id: string, mappingId: string) => request<void>(`/projects/${id}/mappings/${mappingId}`, { method: "DELETE" }),
  snapshots: (id: string) => request<Snapshot[]>(`/projects/${id}/snapshots`),
  restoreSnapshot: (id: string, snapshotId: string) =>
    request<ProjectDetail>(`/projects/${id}/snapshots/${snapshotId}/restore`, { method: "POST" }),

  // pitch drafts
  drafts: (projectId: string) => request<DraftSummary[]>(`/projects/${projectId}/drafts`),
  currentDraft: (projectId: string) => request<Draft>(`/projects/${projectId}/drafts/current`),
  draft: (projectId: string, draftId: string) => request<Draft>(`/projects/${projectId}/drafts/${draftId}`),
  generateDraft: (projectId: string, language?: "id" | "en") =>
    request<Job>(`/projects/${projectId}/drafts`, { method: "POST", body: json({ language }) }),
  editSlide: (projectId: string, draftId: string, index: number, body: Partial<{ title: string; bullets: string[]; notes: string; talk_track: string }>) =>
    request<Draft>(`/projects/${projectId}/drafts/${draftId}/slides/${index}`, { method: "PATCH", body: json(body) }),
  regenerateSlide: (projectId: string, draftId: string, index: number, instruction: string) =>
    request<Job>(`/projects/${projectId}/drafts/${draftId}/slides/${index}/regenerate`, { method: "POST", body: json({ instruction }) }),
  regenerateScript: (projectId: string, draftId: string, part: ScriptPart, instruction: string) =>
    request<Job>(`/projects/${projectId}/drafts/${draftId}/script/${part}/regenerate`, { method: "POST", body: json({ instruction }) }),
  translateDraft: (projectId: string, draftId: string, language: "id" | "en") =>
    request<Job>(`/projects/${projectId}/drafts/${draftId}/translate`, { method: "POST", body: json({ language }) }),
  restoreDraft: (projectId: string, draftId: string) => request<Draft>(`/projects/${projectId}/drafts/${draftId}/restore`, { method: "POST" }),
  draftDownloadUrl: (projectId: string, draftId: string, fmt: "pptx" | "docx" | "pdf") => `/api/projects/${projectId}/drafts/${draftId}/download/${fmt}`,

  // opportunity radar
  radarSearches: (mine = false) => request<RadarSearch[]>(`/radar/searches?mine=${mine}`),
  radarSearch: (id: string) => request<RadarSearch>(`/radar/searches/${id}`),
  createRadarSearch: (body: RadarSearchInput) => request<RadarSearch>("/radar/searches", { method: "POST", body: json(body) }),
  updateRadarSearch: (id: string, body: Partial<RadarSearchInput>) =>
    request<RadarSearch>(`/radar/searches/${id}`, { method: "PATCH", body: json(body) }),
  deleteRadarSearch: (id: string) => request<void>(`/radar/searches/${id}`, { method: "DELETE" }),
  runRadarSearch: (id: string) => request<RadarSearch>(`/radar/searches/${id}/run`, { method: "POST" }),
  radarSignals: (id: string, status = "", minScore = 0) =>
    request<RadarSignal[]>(`/radar/searches/${id}/signals?status=${encodeURIComponent(status)}&min_score=${minScore}`),
  updateSignal: (id: string, status: "new" | "saved" | "dismissed") =>
    request<RadarSignal>(`/radar/signals/${id}`, { method: "PATCH", body: json({ status }) }),
  convertSignal: (id: string, body: { client_name?: string; persona?: string }) =>
    request<ProjectDetail>(`/radar/signals/${id}/convert`, { method: "POST", body: json(body) }),
  notifications: (unread = false) => request<AppNotification[]>(`/notifications?unread=${unread}`),
  unreadCount: () => request<{ count: number }>("/notifications/unread-count"),
  markNotificationsRead: (ids: string[] = []) => request<{ updated: number }>("/notifications/read", { method: "POST", body: json({ ids }) }),

  changePassword: (current_password: string, new_password: string) =>
    request<void>("/auth/password", { method: "POST", body: json({ current_password, new_password }) }),

  // learning & management
  setOutcome: (id: string, body: OutcomeInput) => request<ProjectDetail>(`/projects/${id}/outcome`, { method: "PUT", body: json(body) }),
  outcomeReasons: () => request<{ value: string; label: string }[]>("/outcome-reasons"),
  giveFeedback: (id: string, body: { target: FeedbackTarget; rating: 1 | -1; comment?: string; draft_id?: string }) =>
    request<OutputFeedback>(`/projects/${id}/feedback`, { method: "POST", body: json(body) }),
  feedback: (id: string) => request<OutputFeedback[]>(`/projects/${id}/feedback`),
  overview: (days: number, ownerId = "") => request<Overview>(`/analytics/overview?days=${days}${ownerId ? `&owner_id=${ownerId}` : ""}`),
  projectsCsvUrl: (days: number, ownerId = "") => `/api/analytics/projects.csv?days=${days}${ownerId ? `&owner_id=${ownerId}` : ""}`,
  promptQuality: (days = 180) => request<PromptQuality[]>(`/analytics/prompts?days=${days}`),

  // jobs / audit / system
  job: (id: string) => request<Job>(`/jobs/${id}`),
  jobs: (limit = 50) => request<Job[]>(`/jobs?limit=${limit}`),
  llmCalls: (limit = 100) => request<LLMCall[]>(`/llm-calls?limit=${limit}`),
  llmCall: (id: string) => request<LLMCallDetail>(`/llm-calls/${id}`),
  system: () => request<SystemInfo>("/system"),
};

export function formatLocation(loc: ChunkLocation): string {
  switch (loc.kind) {
    case "page":
      return `Page ${loc.number}`;
    case "slide":
      return `Slide ${loc.number}`;
    case "sheet":
      return `Sheet "${loc.sheet}"`;
    default:
      return loc.number ? `Section ${loc.number}` : "Section";
  }
}

export function formatDate(iso: string | null | undefined, withTime = false): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return withTime
    ? d.toLocaleString("en-GB", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

/** "Rp 2,8 M" style (miliar = billion) for dashboard figures; full numbers stay in the CSV export. */
export function formatIdr(v: number | null | undefined): string {
  if (v == null) return "—";
  if (v >= 1e9) return `Rp ${(v / 1e9).toLocaleString("id-ID", { maximumFractionDigits: 1 })} M`;
  if (v >= 1e6) return `Rp ${(v / 1e6).toLocaleString("id-ID", { maximumFractionDigits: 0 })} jt`;
  return `Rp ${v.toLocaleString("id-ID")}`;
}

export function formatPct(v: number | null | undefined): string {
  return v == null ? "—" : `${Math.round(v * 100)}%`;
}
