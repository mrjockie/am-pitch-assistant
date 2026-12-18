"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Card, ErrorNote, Input, Label, PageHeader, Select, TagInput, Textarea } from "@/components/ui";
import { api } from "@/lib/api";

const PERSONAS = ["Chief Risk Officer (CRO)", "Head of Risk", "CEO / President Director", "CFO", "CIO / CTO", "Head of Digital", "Head of Marketing", "Head of Operations", "Head of Fraud"];
const INDUSTRIES = ["Banking", "Multifinance", "Fintech", "Insurance", "Retail", "Government", "Transportation", "Property", "Telecommunication", "Other"];

export default function NewProjectPage() {
  const router = useRouter();
  const [clientName, setClientName] = useState("");
  const [industry, setIndustry] = useState("");
  const [persona, setPersona] = useState("");
  const [notes, setNotes] = useState("");
  const [meetingDate, setMeetingDate] = useState("");
  const [language, setLanguage] = useState<"id" | "en">("id");
  const [length, setLength] = useState(30);
  const [known, setKnown] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const p = await api.createProject({
        client_name: clientName,
        industry: industry || null,
        persona: persona || null,
        meeting_notes: notes || null,
        meeting_date: meetingDate || null,
        output_language: language,
        pitch_length: length,
        known_problems: known,
      });
      router.push(`/projects/${p.id}`);
    } catch (err) {
      setError((err as Error).message);
      setSaving(false);
    }
  };

  return (
    <div className="max-w-3xl">
      <PageHeader title="New pitch project" subtitle="Only the client name is required. Everything else makes the research sharper." />
      <form onSubmit={submit}>
        <Card className="space-y-5 p-6">
          <div>
            <Label hint="Required">Client name</Label>
            <Input value={clientName} onChange={(e) => setClientName(e.target.value)} placeholder="e.g. PT Maju Bersama Finance" required minLength={2} autoFocus />
          </div>
          <div className="grid gap-5 sm:grid-cols-2">
            <div>
              <Label hint="Leave empty to let research decide">Industry</Label>
              <Input value={industry} onChange={(e) => setIndustry(e.target.value)} list="industries" placeholder="e.g. Multifinance" />
              <datalist id="industries">
                {INDUSTRIES.map((i) => (
                  <option key={i} value={i} />
                ))}
              </datalist>
            </div>
            <div>
              <Label hint="Job title of the person you will meet">Persona</Label>
              <Input value={persona} onChange={(e) => setPersona(e.target.value)} list="personas" placeholder="e.g. Chief Risk Officer (CRO)" />
              <datalist id="personas">
                {PERSONAS.map((p) => (
                  <option key={p} value={p} />
                ))}
              </datalist>
            </div>
          </div>
          <div>
            <Label hint="Internal only — never shown to the client">Meeting notes</Label>
            <Textarea rows={4} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What you already know: context, earlier conversations, who else will join…" />
          </div>
          <div>
            <Label hint="Press Enter after each one. They are kept as 'From AM' and always included.">Problems you already know about (optional)</Label>
            <TagInput value={known} onChange={setKnown} placeholder="e.g. Collection agents cannot reach customers" />
          </div>
          <div className="grid gap-5 sm:grid-cols-3">
            <div>
              <Label>Meeting date</Label>
              <Input type="date" value={meetingDate} onChange={(e) => setMeetingDate(e.target.value)} />
            </div>
            <div>
              <Label hint="Deck and script">Output language</Label>
              <Select value={language} onChange={(e) => setLanguage(e.target.value as "id" | "en")}>
                <option value="id">Bahasa Indonesia</option>
                <option value="en">English</option>
              </Select>
            </div>
            <div>
              <Label>Pitch length</Label>
              <Select value={length} onChange={(e) => setLength(Number(e.target.value))}>
                <option value={15}>15 minutes</option>
                <option value={30}>30 minutes</option>
                <option value={45}>45 minutes</option>
              </Select>
            </div>
          </div>
          <ErrorNote error={error} />
          <div className="flex items-center justify-between border-t border-slate-100 pt-4">
            <p className="text-xs text-slate-500">Research uses public web sources. Each fact will show its link and retrieval date.</p>
            <Button type="submit" loading={saving} disabled={clientName.trim().length < 2}>
              Start research
            </Button>
          </div>
        </Card>
      </form>
    </div>
  );
}
