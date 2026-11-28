import { useRef, useState } from "react";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { Card, Spinner, useToast } from "./ui";
import { Icon } from "./Icon";

type Row = Record<string, string>;

const ALIASES: Record<string, string> = {
  name: "full_name",
  fullname: "full_name",
  full_name: "full_name",
  email: "email",
  "e-mail": "email",
  phone: "phone",
  mobile: "phone",
  location: "location",
  city: "location",
  title: "current_title",
  current_title: "current_title",
  designation: "current_title",
  employer: "current_employer",
  company: "current_employer",
  current_employer: "current_employer",
  experience: "total_experience",
  "total experience": "total_experience",
  total_experience: "total_experience",
  notice: "notice_days",
  notice_days: "notice_days",
  skills: "skills",
  resume: "resume_text",
  resume_text: "resume_text",
  source: "source",
};

/** Split one CSV line, honouring double quotes. */
function cells(line: string): string[] {
  const out: string[] = [];
  let current = "";
  let quoted = false;
  for (let index = 0; index < line.length; index += 1) {
    const char = line[index];
    if (char === '"') {
      if (quoted && line[index + 1] === '"') {
        current += '"';
        index += 1;
      } else {
        quoted = !quoted;
      }
    } else if (char === "," && !quoted) {
      out.push(current.trim());
      current = "";
    } else {
      current += char;
    }
  }
  out.push(current.trim());
  return out;
}

function parseCsv(text: string): Row[] {
  const lines = text.split(/\r?\n/).filter((line) => line.trim().length > 0);
  if (lines.length < 2) return [];
  const headers = cells(lines[0]).map((header) => ALIASES[header.toLowerCase().trim()] ?? header.toLowerCase().trim());
  return lines.slice(1).map((line) => {
    const values = cells(line);
    const row: Row = {};
    headers.forEach((header, index) => {
      row[header] = values[index] ?? "";
    });
    return row;
  });
}

export function ManualImportCard() {
  const toast = useToast();
  const pool = useAsync(() => api.talentPool(), []);
  const fileRef = useRef<HTMLInputElement>(null);
  const [fileName, setFileName] = useState("");
  const [rows, setRows] = useState<Row[]>([]);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ imported: number; updated: number; skipped: number; pool_size: number } | null>(null);

  const valid = rows.filter((row) => (row.email ?? "").includes("@")).length;

  const onFile = async (file: File | null) => {
    setResult(null);
    setFileName(file?.name ?? "");
    if (!file) {
      setRows([]);
      return;
    }
    const parsed = parseCsv(await file.text());
    setRows(parsed);
    if (parsed.length === 0) toast.show("No rows found — the first line must be a header", true);
  };

  const upload = async () => {
    setBusy(true);
    try {
      const response = await api.importTalentPool(rows);
      setResult(response);
      toast.show(`${response.imported + response.updated} rows in the talent pool`);
      setRows([]);
      if (fileRef.current) fileRef.current.value = "";
      setFileName("");
      pool.reload();
    } catch (error) {
      toast.show(error instanceof Error ? error.message : "Import failed", true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title="Manual sourcing — CSV upload"
      subtitle="No Naukri or LinkedIn API yet? Export a list and paste it here. The `manual` channel serves these rows to every requisition."
      actions={
        <span className="tiny muted-2">{pool.data ? `${pool.data.total} in pool` : ""}</span>
      }
    >
      <div className="row" style={{ gap: 12, flexWrap: "wrap", alignItems: "center" }}>
        <input
          ref={fileRef}
          type="file"
          accept=".csv,text/csv"
          onChange={(event) => onFile(event.target.files?.[0] ?? null)}
          className="input"
          style={{ maxWidth: 320 }}
          aria-label="Candidate CSV"
        />
        <span className="tiny muted-2">
          {fileName ? `${fileName} · ${rows.length} rows · ${valid} with email` : "Headers: name, email, phone, location, title, employer, experience, notice_days, skills, domains, resume_text"}
        </span>
        <button
          className="btn sm primary"
          onClick={upload}
          disabled={busy || valid === 0}
          style={{ marginLeft: "auto" }}
        >
          {busy ? <Spinner /> : <Icon name="file" size={13} />} Import {valid || ""}
        </button>
      </div>

      {rows.length > 0 && valid < rows.length && (
        <div className="tiny" style={{ marginTop: 8, color: "var(--warn)" }}>
          {rows.length - valid} row(s) without an email will be skipped — the pipeline needs a contact
          channel for outreach.
        </div>
      )}

      {result && (
        <div className="callout info" role="status" style={{ marginTop: 12 }}>
          <Icon name="check" size={15} />
          <div>
            Imported {result.imported}, updated {result.updated}, skipped {result.skipped}. Pool now holds{" "}
            {result.pool_size} candidates. Launch a requisition and the manual channel will surface them
            in sourcing.
          </div>
        </div>
      )}
    </Card>
  );
}
