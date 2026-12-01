
"use client";

import { useEffect, useState } from "react";
import {
  BookOpen,
  ChevronDown,
  ChevronUp,
  AlertCircle,
  ShieldAlert,
  RefreshCw,
} from "lucide-react";

type TechnicalThreshold = {
  parameter: string;
  value: number | string;
  unit: string;
  applies_to: string;
  source_id: string;
  source_location: string;
  status: string;
  caution?: string;
};

type CheckpointGuidance = {
  checkpoint_no: number;
  name: string;
  section_name: string;
  classification: string;
  purpose: string;
  inspection_steps: string[];
  normal_condition: string;
  defect_conditions: string[];
  pass_criteria: string;
  fail_criteria: string;
  technical_thresholds: TechnicalThreshold[];
  technical_answer_status: string;
  technical_answer_source: string[];
  verification_note: string | null;
  specification_warning: string | null;
  decision_boundary: string;
};

const API_BASE =
  process.env.NEXT_PUBLIC_INSPECTION_KNOWLEDGE_API_URL ||
  "http://127.0.0.1:8000";

export default function CheckpointTechnicalGuidance({
  checkpointNo,
}: {
  checkpointNo: number;
}) {
  const [expanded, setExpanded] = useState(false);
  const [guidance, setGuidance] = useState<CheckpointGuidance | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    if (!expanded || guidance) return;

    const controller = new AbortController();

    async function fetchGuidance() {
      setLoading(true);
      setError("");

      try {
        const response = await fetch(
          `${API_BASE}/checkpoints/${checkpointNo}`,
          { signal: controller.signal }
        );

        if (!response.ok) {
          throw new Error(
            response.status === 404
              ? "Technical guidance not found for this checkpoint."
              : `Knowledge API error (${response.status}).`
          );
        }

        const data: CheckpointGuidance = await response.json();
        setGuidance(data);
      } catch (err) {
        if (err instanceof Error && err.name === "AbortError") return;

        setError(
          err instanceof Error
            ? err.message
            : "Unable to load technical guidance."
        );
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    fetchGuidance();

    return () => controller.abort();
  }, [expanded, checkpointNo, guidance, retryCount]);

  return (
    <section className="mt-4 overflow-hidden rounded-xl border border-[#DDE6D9] bg-[#F8FAF6]">
      <button
        type="button"
        onClick={() => setExpanded((previous) => !previous)}
        aria-expanded={expanded}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition hover:bg-[#F0F4EC]"
      >
        <span className="flex items-center gap-2 text-xs font-bold text-[#315D40]">
          <BookOpen size={16} />
          Technical Guidance
          <span className="rounded-full bg-[#E7EFE3] px-2 py-0.5 text-[9px] font-semibold">
            Reference only
          </span>
        </span>

        {expanded ? (
          <ChevronUp size={16} className="text-[#697267]" />
        ) : (
          <ChevronDown size={16} className="text-[#697267]" />
        )}
      </button>

      {expanded && (
        <div className="space-y-4 border-t border-[#DDE6D9] p-4">
          {loading && (
            <p className="text-xs text-[#697267]" role="status">
              Loading technical guidance...
            </p>
          )}

          {error && (
            <div className="rounded-lg border border-[#EBC4BA] bg-[#FDF3F0] p-3">
              <div className="flex items-start gap-2 text-xs text-[#A34836]">
                <AlertCircle size={15} className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>

              <button
                type="button"
                onClick={() => {
                  setError("");
                  setRetryCount((count) => count + 1);
                }}
                disabled={loading}
                className="mt-3 inline-flex items-center gap-2 text-[10px] font-bold text-[#315D40] disabled:opacity-50"
              >
                <RefreshCw size={12} />
                Retry
              </button>
            </div>
          )}

          {guidance && (
            <>
              <div>
                <p className="text-[9px] font-bold uppercase tracking-wide text-[#92958A]">
                  Checkpoint {guidance.checkpoint_no} · {guidance.section_name}
                </p>
                <h4 className="mt-1 text-sm font-bold text-[#26332A]">
                  {guidance.name}
                </h4>
              </div>

              <GuidanceBlock title="Purpose">
                {guidance.purpose}
              </GuidanceBlock>

              <GuidanceBlock title="Inspection steps">
                <ol className="list-decimal space-y-1.5 pl-4">
                  {guidance.inspection_steps?.map((step, index) => (
                    <li key={index}>{step}</li>
                  ))}
                </ol>
              </GuidanceBlock>

              <GuidanceBlock title="Normal condition">
                {guidance.normal_condition}
              </GuidanceBlock>

              <GuidanceBlock title="Defect conditions">
                <ul className="list-disc space-y-1.5 pl-4">
                  {guidance.defect_conditions?.map((defect, index) => (
                    <li key={index}>{defect}</li>
                  ))}
                </ul>
              </GuidanceBlock>

              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-[#DDE8DC] bg-white p-3">
                  <p className="mb-2 text-[10px] font-bold text-[#315D40]">
                    Pass criteria · Reference
                  </p>
                  <p className="text-[11px] leading-5 text-[#526052]">
                    {guidance.pass_criteria || "Not available"}
                  </p>
                </div>

                <div className="rounded-lg border border-[#EBCFC6] bg-white p-3">
                  <p className="mb-2 text-[10px] font-bold text-[#A34836]">
                    Fail criteria · Reference
                  </p>
                  <p className="text-[11px] leading-5 text-[#526052]">
                    {guidance.fail_criteria || "Not available"}
                  </p>
                </div>
              </div>

              {guidance.technical_thresholds?.length > 0 && (
                <GuidanceBlock title="Technical thresholds">
                  <div className="space-y-3">
                    {guidance.technical_thresholds.map((item, index) => (
                      <div
                        key={index}
                        className="rounded-lg border border-[#E8E4D9] bg-white p-3"
                      >
                        <p className="text-[11px] font-bold text-[#344337]">
                          {item.parameter}
                        </p>

                        <p className="mt-1 text-sm font-extrabold text-[#315D40]">
                          {item.value} {item.unit}
                        </p>

                        <div className="mt-2 space-y-1 text-[10px] text-[#697267]">
                          <p>Applies to: {item.applies_to}</p>
                          <p>Source: {item.source_id}</p>
                          <p>Reference: {item.source_location}</p>
                          <p>Status: {item.status.replaceAll("_", " ")}</p>
                        </div>

                        {item.caution && (
                          <p className="mt-2 rounded-md bg-[#F8F4E9] p-2 text-[10px] leading-4 text-[#8A6A3F]">
                            {item.caution}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                </GuidanceBlock>
              )}

              <GuidanceBlock title="Sources and verification">
                <div className="space-y-2">
                  <p>
                    Research status:{" "}
                    <strong>
                      {guidance.technical_answer_status?.replaceAll("_", " ")}
                    </strong>
                  </p>

                  {guidance.technical_answer_source?.length > 0 && (
                    <div>
                      <p className="mb-1 font-semibold">Source IDs:</p>
                      <ul className="list-disc space-y-1 pl-4">
                        {guidance.technical_answer_source.map((source) => (
                          <li key={source}>{source}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {guidance.verification_note && (
                    <p className="rounded-lg bg-[#F1F3EB] p-3 leading-5">
                      {guidance.verification_note}
                    </p>
                  )}
                </div>
              </GuidanceBlock>

              {guidance.specification_warning && (
                <div className="rounded-lg border border-[#E8D8B7] bg-[#FBF6E9] p-3 text-[10px] leading-5 text-[#8A6A3F]">
                  <strong>Specification warning:</strong>{" "}
                  {guidance.specification_warning}
                </div>
              )}

              <div className="rounded-lg border border-[#E8D8B7] bg-[#FBF6E9] p-3">
                <div className="mb-2 flex items-center gap-2 text-[10px] font-bold text-[#8A6A3F]">
                  <ShieldAlert size={14} />
                  Decision boundary
                </div>
                <p className="text-[10px] leading-5 text-[#6E604B]">
                  {guidance.decision_boundary}
                </p>
              </div>
            </>
          )}
        </div>
      )}
    </section>
  );
}

function GuidanceBlock({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <h5 className="mb-1.5 text-[10px] font-bold uppercase tracking-wide text-[#697267]">
        {title}
      </h5>
      <div className="text-[11px] leading-5 text-[#526052]">
        {children}
      </div>
    </div>
  );
}
