"use client";

import Image from "next/image";
import type { FormEvent } from "react";
import { useState } from "react";
import { motion } from "framer-motion";
import {
  ArrowRight,
  BrainCircuit,
  Check,
  ChevronRight,
  Cloud,
  Cpu,
  DatabaseZap,
  GitBranch,
  LockKeyhole,
  Orbit,
  Play,
  ShieldCheck,
  TerminalSquare,
} from "lucide-react";

const fadeUp = {
  initial: { opacity: 0, y: 18 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.72, ease: "easeOut" as const },
};

const pillars = [
  {
    icon: BrainCircuit,
    title: "Autonomous investigation",
    body: "Labrynn plans the work, chooses tools, writes scripts, runs code, checks failures, and keeps moving until the question is actually handled.",
  },
  {
    icon: ShieldCheck,
    title: "Evidence-gated answers",
    body: "Claims are tied to observations, files, tests, artifacts, and run history. Unsupported conclusions are blocked or marked clearly.",
  },
  {
    icon: GitBranch,
    title: "Replayable research paths",
    body: "The run graph remembers every step so results can be inspected, resumed, repeated, or turned into a durable workflow.",
  },
];

const powers = [
  ["Paper reproduction", "Upload, name, or link a paper. Labrynn extracts the method, rebuilds the data path, reruns the analysis, and reports what reproduces."],
  ["Research reproducibility", "Every run keeps the files, code, tool calls, outputs, artifacts, evidence refs, caveats, and final claims needed to inspect it later."],
  ["Experiment engine", "Turn hypotheses into local experiments with controls, alternate explanations, falsification checks, and repeatable outputs."],
  ["Dataset construction", "Fetch, clean, reshape, join, validate, and export datasets instead of only commenting on them."],
  ["Model building", "Train baselines, compare candidates, preserve metrics, and keep models only when they beat the prior result."],
  ["Moonshot search", "When no known route exists, generate ideas, test them, reject weak ones, and keep searching for stronger approaches."],
];

const timeline = [
  ["01", "Map the frontier", "Read the problem, prior art, baselines, constraints, and known failure modes."],
  ["02", "Generate candidates", "Create competing hypotheses, algorithms, experiments, and ablations."],
  ["03", "Run the tournament", "Execute tests, score held-out cases, falsify weak routes, and retry stronger ones."],
  ["04", "Promote or reject", "Keep only ideas that beat the baseline with evidence, caveats, and replayable artifacts."],
];

const moonshotCapabilities = [
  ["Prior-art map", "Find what already exists before claiming novelty."],
  ["Candidate swarm", "Generate diverse approaches instead of one polished guess."],
  ["Held-out tests", "Separate real improvement from overfit luck."],
  ["Evidence package", "Preserve the code, data, failures, and promotion reason."],
];

const moonshotExamples = [
  "new algorithms",
  "hardware-aware optimization",
  "research strategy",
  "model/data methods",
];

const moonshotProofs = [
  ["Baseline first", "Known approaches are rebuilt before Labrynn claims a better route."],
  ["Held-out pressure", "Candidates are judged on data or cases they were not tuned against."],
  ["Replayable trail", "Every promoted idea keeps its code, evidence, artifacts, and refusal history."],
];

const productShots = [
  ["Investigation", "Questions, data, and saved work in one workspace.", "/product-investigate.png"],
  ["Pipeline design", "Follow the method from input to output.", "/product-live-run.png"],
  ["Analysis", "Read the discussion alongside the results.", "/product-model-experiments.png"],
  ["Model comparison", "Inspect candidate metrics and diagnostics.", "/product-pipeline.png"],
];

const modelModes = [
  ["8B", "Slow apprentice", "Can follow a narrow handoff and reuse durable evidence."],
  ["20B", "Default worker", "Enough reasoning for serious local work when the harness is strong."],
  ["120B+", "Fast senior", "Explores fewer dead ends because the harness already owns the proof path."],
];

const guarantees = [
  "Local-first workspace",
  "Research reproducibility",
  "Model-agnostic adapters",
  "Durable run memory",
  "Evidence-linked claims",
  "Sandboxed execution",
  "Artifact recovery",
  "Paper-to-reproduction",
  "Moonshot search",
];

const heroStages = [
  {
    label: "Inspect",
    activity: "Read the paper and identify its method, inputs, and reported result.",
    reply: "The method and its required inputs are mapped. The result is not verified yet.",
    completed: 1,
  },
  {
    label: "Rebuild",
    activity: "Recreate the method locally and rerun the analysis.",
    reply: "The method has been rebuilt and run. Its output still needs to be checked against the paper.",
    completed: 2,
  },
  {
    label: "Verify",
    activity: "Compare the rerun with the paper and preserve the evidence.",
    reply: "The rerun produced an artifact. One reported figure does not reproduce; the difference is retained for inspection.",
    completed: 4,
  },
];

const heroFiles = [
  ["userintent.labrynn", "1 KB", "Request: reproduce a reported result locally and explain any mismatch."],
  ["research_direction.labrynn", "2 KB", "Method: inspect the paper, rebuild the analysis, then compare its reported figures."],
  ["evidence.labrynn", "9 KB", "Evidence: paper reading, local rerun, comparison, and generated artifact."],
  ["findings.labrynn", "4 KB", "Finding: one reported figure differs from the local rerun; investigate the cause."],
] as const;

const accessAudiences = [
  {
    key: "early_access",
    title: "Early access",
    body: "For people who want to try Labrynn on real work.",
    subject: "Labrynn early access request",
    fields: [
      { name: "email", label: "Email", rows: 1 },
      { name: "use_case", label: "What would you use Labrynn for?", rows: 2 },
    ],
    cta: "Request early access",
  },
  {
    key: "founding_engineers",
    title: "Founding engineers",
    body: "For builders who want to help make Labrynn a serious local-first research harness.",
    subject: "Labrynn founding engineer interest",
    fields: [
      { name: "name", label: "Name", rows: 1 },
      { name: "email", label: "Email", rows: 1 },
      { name: "location", label: "Location / timezone", rows: 1 },
      { name: "github", label: "GitHub / portfolio / strongest proof of work", rows: 1 },
      { name: "systems", label: "What hard systems, agents, research tools, infra, or ML projects have you built?", rows: 4 },
      { name: "labrynn", label: "Which part of Labrynn would you want to own first?", rows: 3 },
      { name: "why", label: "Why do you want to join this early?", rows: 3 },
    ],
    cta: "Reach out as engineer",
  },
];

function LogoMark() {
  return (
    <span className="relative grid size-9 place-items-center rounded-2xl border border-white/12 bg-white/[0.06] shadow-[0_0_34px_rgba(125,173,255,0.18)]">
      <Image src="/logo.png" alt="" width={23} height={23} className="object-contain" priority />
      <span className="absolute inset-0 rounded-2xl ring-1 ring-white/10" />
    </span>
  );
}

function MiniChart() {
  return (
    <div className="relative h-40 overflow-hidden rounded-2xl border border-white/10 bg-[#080b12]/80 p-4">
      <div className="absolute inset-x-0 top-1/2 border-t border-white/[0.06]" />
      <div className="absolute inset-x-0 top-1/4 border-t border-white/[0.04]" />
      <div className="absolute inset-x-0 bottom-1/4 border-t border-white/[0.04]" />
      <svg viewBox="0 0 420 150" className="relative h-full w-full overflow-visible">
        <defs>
          <linearGradient id="lineGlow" x1="0" x2="1">
            <stop offset="0%" stopColor="#7dd3fc" />
            <stop offset="55%" stopColor="#a7f3d0" />
            <stop offset="100%" stopColor="#f8fafc" />
          </linearGradient>
          <filter id="glow">
            <feGaussianBlur stdDeviation="4" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <path
          d="M4 126 C48 124 62 111 92 105 C139 96 142 72 184 68 C221 64 231 91 268 78 C305 65 307 36 350 30 C382 26 398 18 416 14"
          fill="none"
          stroke="url(#lineGlow)"
          strokeLinecap="round"
          strokeWidth="4"
          filter="url(#glow)"
        />
        {[4, 92, 184, 268, 350, 416].map((x, index) => {
          const y = [126, 105, 68, 78, 30, 14][index];
          return <circle key={x} cx={x} cy={y} r="5" fill="#e2e8f0" />;
        })}
      </svg>
    </div>
  );
}

export default function Home() {
  const [activeAccessAudience, setActiveAccessAudience] = useState(0);
  const [heroStage, setHeroStage] = useState(2);
  const [heroFile, setHeroFile] = useState<string | null>(null);
  const [accessStatus, setAccessStatus] = useState({
    state: "idle",
    message: "",
  });
  const selectedAccessAudience = accessAudiences[activeAccessAudience];

  async function handleAccessSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const form = event.currentTarget;
    const formData = new FormData(form);
    const payload: Record<string, string> = {
      audience: selectedAccessAudience.key,
    };

    selectedAccessAudience.fields.forEach((field) => {
      payload[field.name] = String(formData.get(field.name) || "");
    });

    setAccessStatus({ state: "submitting", message: "Sending request…" });

    try {
      const response = await fetch("/.netlify/functions/access-request", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const result = await response.json().catch(() => ({}));

      if (!response.ok || !result.ok) {
        throw new Error(result.message || "Could not submit request.");
      }

      form.reset();
      setAccessStatus({
        state: result.already ? "already" : "success",
        message: result.message || "Request received. I’ll reach out soon.",
      });
    } catch (error) {
      setAccessStatus({
        state: "error",
        message:
          error instanceof Error
            ? error.message
            : "Could not submit request. Email onkar@labrynn.com directly.",
      });
    }
  }

  return (
    <main className="min-h-screen overflow-hidden bg-[#03040a] text-white">
      <div className="ambient-bg fixed inset-0 -z-20" />
      <div className="grid-bg fixed inset-0 -z-10 opacity-40" />
      <div className="noise fixed inset-0 -z-10 opacity-[0.09]" />

      <header className="fixed inset-x-0 top-0 z-50 border-b border-white/[0.07] bg-[#050711]/70 backdrop-blur-2xl">
        <nav className="mx-auto flex h-17 w-full max-w-[1500px] items-center justify-between px-5 sm:px-8">
          <a href="#" className="flex items-center gap-3">
            <LogoMark />
            <span className="text-sm font-semibold uppercase tracking-[0.2em] text-slate-100">Labrynn</span>
          </a>

          <div className="hidden items-center gap-1 rounded-full border border-white/[0.08] bg-white/[0.035] p-1 text-[0.72rem] font-medium uppercase tracking-[0.12em] text-slate-400 lg:flex">
            {["Harness", "Run locally", "Product", "Moonshot", "Access"].map((item) => (
              <a key={item} href={`#${item.toLowerCase().replaceAll(" ", "-")}`} className="rounded-full px-4 py-2 transition hover:bg-white/[0.07] hover:text-white">
                {item}
              </a>
            ))}
          </div>

          <a href="#access" className="group inline-flex items-center gap-2 rounded-full border border-white/12 bg-white/[0.07] px-4 py-2 text-sm text-slate-200 transition hover:border-cyan-200/35 hover:bg-cyan-200/10 hover:text-white">
            Request access
            <ChevronRight className="size-4 transition group-hover:translate-x-0.5" />
          </a>
        </nav>
      </header>

      <section id="harness" className="relative mx-auto grid min-h-screen w-full max-w-[1500px] grid-cols-1 items-center gap-12 px-5 pb-16 pt-28 sm:px-8 lg:grid-cols-[0.88fr_1.12fr] lg:pt-24">
        <div className="relative z-10">
          <motion.h1 {...fadeUp} transition={{ ...fadeUp.transition, delay: 0.07 }} className="max-w-5xl text-[4rem] font-semibold leading-[0.88] tracking-[-0.075em] text-white sm:text-[5.8rem] lg:text-[6.9rem]">
            The agentic lab that can prove what it did.
          </motion.h1>

          <motion.p {...fadeUp} transition={{ ...fadeUp.transition, delay: 0.14 }} className="mt-7 max-w-2xl text-lg leading-8 text-slate-400 sm:text-xl">
            Labrynn is a local first autonomous research environment for reproducible work: reproduce papers, build datasets, run experiments, train models, verify claims, and preserve every step behind the answer.
          </motion.p>

          <motion.div {...fadeUp} transition={{ ...fadeUp.transition, delay: 0.21 }} className="mt-9 flex flex-col gap-3 sm:flex-row">
            <a href="#product" className="inline-flex items-center justify-center gap-2 rounded-2xl bg-white px-5 py-3 text-sm font-semibold text-[#050711] transition hover:bg-cyan-100">
              See the product
              <ArrowRight className="size-4" />
            </a>
            <a href="#moonshot" className="inline-flex items-center justify-center gap-2 rounded-2xl border border-white/12 bg-white/[0.055] px-5 py-3 text-sm font-semibold text-slate-200 transition hover:border-white/24 hover:bg-white/[0.1]">
              Watch the system think
              <Play className="size-4" />
            </a>
          </motion.div>

          <motion.a {...fadeUp} transition={{ ...fadeUp.transition, delay: 0.25 }} href="#run-locally" className="mt-6 inline-flex items-center gap-2 text-sm font-medium text-cyan-100 transition hover:text-white">
            Choose Labrynn tokens or run locally with Ollama
            <ArrowRight className="size-4" />
          </motion.a>

          <motion.div {...fadeUp} transition={{ ...fadeUp.transition, delay: 0.28 }} className="mt-10 grid max-w-xl grid-cols-3 gap-3">
            {[
              ["Reproduce", "papers"],
              ["Run", "experiments"],
              ["Verify", "claims"],
            ].map(([top, bottom]) => (
              <div key={top} className="rounded-2xl border border-white/[0.08] bg-white/[0.045] p-4">
                <div className="text-lg font-semibold tracking-[-0.03em] text-white">{top}</div>
                <div className="mt-1 text-xs uppercase tracking-[0.12em] text-slate-500">{bottom}</div>
              </div>
            ))}
          </motion.div>
        </div>

        <motion.div {...fadeUp} transition={{ ...fadeUp.transition, delay: 0.12 }} className="relative">
          <div className="absolute -inset-8 rounded-[3.2rem] bg-[radial-gradient(circle,rgba(125,211,252,0.18),transparent_62%)] blur-2xl" />
          <div className="hero-shell relative overflow-hidden rounded-[2.35rem] p-3">
            <div className="flex items-center justify-between border-b border-white/[0.08] px-4 py-3">
              <div className="flex items-center gap-2">
                <span className="size-2.5 rounded-full bg-[#ff647c]" />
                <span className="size-2.5 rounded-full bg-[#ffd166]" />
                <span className="size-2.5 rounded-full bg-[#43d39e]" />
              </div>
              <div className="hidden items-center gap-5 font-mono text-xs text-slate-500 sm:flex">
                <span>Memory <b className="font-normal text-cyan-200">5.2 / 16 GB</b></span>
                <span>CPU <b className="font-normal text-slate-300">10 cores</b></span>
                <span>Sandbox <b className="font-normal text-slate-300">30s cap</b></span>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.08] px-4 py-2 text-[11px] text-slate-500">
              <span>Interactive workflow preview · illustrative, not a live run</span>
              <span>Select a stage or file to inspect</span>
            </div>

            <div className="grid gap-3 p-3 xl:grid-cols-[0.72fr_1.28fr]">
              <aside className="rounded-[1.55rem] border border-white/[0.08] bg-black/20 p-4">
                <div className="mb-4 flex items-center justify-between">
                  <span className="text-xs uppercase tracking-[0.16em] text-slate-500">Research state</span>
                  <LockKeyhole className="size-4 text-slate-500" />
                </div>
                {heroFiles.map(([file, size]) => (
                  <button key={file} type="button" aria-pressed={heroFile === file} onClick={() => setHeroFile(heroFile === file ? null : file)} className={`mb-1 flex w-full items-center justify-between gap-3 rounded-lg px-2 py-1.5 text-left text-sm transition hover:bg-white/[0.07] focus-visible:outline-2 focus-visible:outline-cyan-300 ${heroFile === file ? "bg-cyan-200/[0.09] text-cyan-100" : "text-slate-300"}`}>
                    <span className="truncate">{file}</span>
                    <span className="shrink-0 font-mono text-xs text-slate-600">{size}</span>
                  </button>
                ))}
                <div className="mt-6 rounded-2xl border border-white/[0.08] bg-white/[0.035] p-4">
                  {heroFile ? (
                    <>
                      <div className="mb-2 break-all font-mono text-xs text-cyan-100/70">{heroFile}</div>
                      <p className="text-sm leading-6 text-slate-300">{heroFiles.find(([file]) => file === heroFile)?.[2]}</p>
                    </>
                  ) : (
                    <>
                      <div className="mb-2 flex items-center gap-2 text-xs uppercase tracking-[0.13em] text-cyan-100/70">
                        <Orbit className="size-4" />
                        Active loop
                      </div>
                      <div className="space-y-2 text-sm text-slate-400">
                        <div>plan → run → verify</div>
                        <div>recover → persist → replay</div>
                      </div>
                    </>
                  )}
                </div>
              </aside>

              <div className="rounded-[1.55rem] border border-white/[0.08] bg-[#0d111b]/90 p-5">
                <div className="mb-5 flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                  <div>
                    <div className="text-sm font-medium text-white">Investigation</div>
                    <div className="mt-1 font-mono text-xs text-slate-500">read paper.pdf · rebuild method · rerun tests</div>
                  </div>
                  <span className="w-fit rounded-full border border-emerald-300/15 bg-emerald-300/10 px-3 py-1 text-xs text-emerald-100">{heroStage === 2 ? "evidence linked" : "checking"}</span>
                </div>

                <div className="mb-4 flex gap-2" role="group" aria-label="Preview research stage">
                  {heroStages.map((stage, index) => (
                    <button key={stage.label} type="button" aria-pressed={heroStage === index} onClick={() => setHeroStage(index)} className={`rounded-full border px-3 py-1.5 text-xs transition focus-visible:outline-2 focus-visible:outline-cyan-300 ${heroStage === index ? "border-cyan-200/40 bg-cyan-200/10 text-cyan-100" : "border-white/10 text-slate-400 hover:border-white/25 hover:text-white"}`}>
                      {index + 1}. {stage.label}
                    </button>
                  ))}
                </div>

                <div className="space-y-3">
                  <div className="ml-auto max-w-[78%] rounded-2xl border border-white/10 bg-white/[0.075] px-4 py-3 text-sm text-slate-200">
                    Can you reproduce this result locally?
                  </div>
                  <div className="max-w-[88%] rounded-2xl border border-white/10 bg-black/20 px-4 py-3 text-sm leading-6 text-slate-300">
                    {heroStages[heroStage].reply}
                  </div>
                </div>

                <div className="mt-5 grid gap-3 lg:grid-cols-[1.05fr_0.95fr]">
                  <div>
                    {heroStage === 2 ? <MiniChart /> : <div className="flex h-40 items-center rounded-2xl border border-white/10 bg-[#080b12]/80 p-5 text-sm leading-6 text-slate-400">{heroStages[heroStage].activity}</div>}
                    {heroStage === 2 && <p className="mt-2 text-[11px] text-slate-500">Illustrative figure · not measured data</p>}
                  </div>
                  <div className="rounded-2xl border border-white/10 bg-black/20 p-4">
                    <div className="mb-3 text-xs uppercase tracking-[0.15em] text-slate-500">Gate verdict</div>
                    {[
                      ["paper parsed", "passed"],
                      ["method rebuilt", "passed"],
                      ["claims grounded", "passed"],
                      ["artifact", "created"],
                    ].map(([label, status], index) => (
                      <div key={label} className="mb-3 flex items-center justify-between text-sm">
                        <span className="text-slate-400">{label}</span>
                        <span className={index < heroStages[heroStage].completed ? "text-cyan-100" : "text-slate-600"}>{index < heroStages[heroStage].completed ? status : "pending"}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </motion.div>
      </section>

      <section id="run-locally" className="mx-auto w-full max-w-[1500px] scroll-mt-20 px-5 py-20 sm:px-8">
        <div className="mb-10 flex flex-col justify-between gap-6 border-b border-white/[0.08] pb-7 lg:flex-row lg:items-end">
          <div>
            <p className="eyebrow">Choose how Labrynn runs</p>
            <h2 className="max-w-3xl text-4xl font-semibold tracking-[-0.055em] text-white sm:text-6xl">
              Your research. Your choice of model.
            </h2>
          </div>
          <p className="max-w-xl text-base leading-7 text-slate-400">
            Use Labrynn-provided model tokens for a quick start, or bring the model onto your own machine. The research harness stays the same.
          </p>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          <article className="glass-card flex min-h-80 flex-col rounded-[2rem] p-7 sm:p-9">
            <div className="mb-10 flex size-12 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.06] text-slate-200">
              <Cloud className="size-6" />
            </div>
            <p className="mb-3 font-mono text-xs uppercase tracking-[0.16em] text-slate-500">Labrynn tokens</p>
            <h3 className="text-3xl font-semibold tracking-[-0.05em] text-white">Start without model setup.</h3>
            <p className="mt-4 max-w-lg text-base leading-7 text-slate-400">
              Use model access provided by Labrynn. Your files and research state remain in your local workspace; the hosted model receives the context needed for each request.
            </p>
          </article>
          <article className="glass-card relative flex min-h-80 flex-col overflow-hidden rounded-[2rem] border-cyan-200/25 p-7 sm:p-9">
            <div className="pointer-events-none absolute -right-20 -top-24 size-72 rounded-full bg-cyan-300/[0.1] blur-3xl" />
            <div className="relative mb-10 flex size-12 items-center justify-center rounded-2xl border border-cyan-200/20 bg-cyan-200/10 text-cyan-100">
              <Cpu className="size-6" />
            </div>
            <p className="relative mb-3 font-mono text-xs uppercase tracking-[0.16em] text-cyan-100/70">Fully local</p>
            <h3 className="relative text-3xl font-semibold tracking-[-0.05em] text-white">Run the whole lab on your machine.</h3>
            <p className="relative mt-4 max-w-lg text-base leading-7 text-slate-400">
              Connect Ollama or another local model server. Inference, scripts, datasets, evidence, and artifacts stay on your device, with no hosted model API required.
            </p>
          </article>
        </div>
        <p className="mt-5 text-sm text-slate-500">
          Labrynn-provided tokens and Ollama-only inference are in development. Fetching external sources still requires internet access.
        </p>
      </section>

      <section id="product" className="mx-auto w-full max-w-[1500px] px-5 py-20 sm:px-8">
        <div className="mb-10 flex flex-col justify-between gap-6 border-b border-white/[0.08] pb-7 lg:flex-row lg:items-end">
          <div>
            <p className="eyebrow">Product</p>
            <h2 className="max-w-3xl text-4xl font-semibold tracking-[-0.055em] text-white sm:text-6xl">
              Not a chatbot. A control room for autonomous work.
            </h2>
          </div>
          <p className="max-w-xl text-base leading-7 text-slate-400">
            The app shows what matters during research: files, memory, tool calls, charts, artifacts, gates, and the exact trail behind an answer.
          </p>
        </div>

        <div className="grid gap-4 lg:grid-cols-4">
          {productShots.map(([label, title, image]) => (
            <article key={label} className="glass-card group overflow-hidden rounded-[1.75rem] p-3">
              <div className="relative aspect-video overflow-hidden rounded-[1.2rem] border border-white/[0.08] bg-black/30">
                <Image src={image} alt={`${label} interface preview`} fill sizes="(max-width: 1024px) 100vw, 25vw" className="object-contain transition duration-700 group-hover:scale-[1.02]" />
              </div>
              <div className="p-3">
                <div className="mb-2 text-xs uppercase tracking-[0.16em] text-cyan-100/60">{label}</div>
                <h3 className="text-lg font-medium leading-6 tracking-[-0.02em] text-white">{title}</h3>
              </div>
            </article>
          ))}
        </div>
        <p className="mt-4 text-xs text-slate-500">Interface previews; figures shown are illustrative.</p>
      </section>

      <section className="mx-auto w-full max-w-[1500px] px-5 py-20 sm:px-8">
        <div className="mb-10 grid gap-6 border-b border-white/[0.08] pb-7 lg:grid-cols-[0.9fr_1.1fr] lg:items-end">
          <div>
            <p className="eyebrow">Capabilities</p>
            <h2 className="max-w-3xl text-4xl font-semibold tracking-[-0.055em] text-white sm:text-6xl">
              From paper to proof, not prompt to prose.
            </h2>
          </div>
          <p className="max-w-2xl text-base leading-7 text-slate-400">
            Labrynn is built to do the work around the answer: reproduce papers, create datasets,
            run experiments, train baselines, compare hypotheses, and keep the evidence trail.
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {powers.map(([title, body]) => (
            <article key={title} className="glass-card rounded-[1.75rem] p-6">
              <h3 className="mb-3 text-2xl font-medium tracking-[-0.04em] text-white">{title}</h3>
              <p className="text-sm leading-6 text-slate-400">{body}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="mx-auto grid w-full max-w-[1500px] gap-4 px-5 py-20 sm:px-8 lg:grid-cols-[0.82fr_1.18fr]">
        <div className="glass-card rounded-[2rem] p-7 sm:p-9">
          <p className="eyebrow">Harness</p>
          <h2 className="text-4xl font-semibold tracking-[-0.055em] text-white sm:text-6xl">
            The moat is the system around the model.
          </h2>
          <p className="mt-6 text-base leading-8 text-slate-400">
            Models get better inside Labrynn because the harness owns the boring, critical parts: state, execution, paper-to-code reproduction, verification, recovery, persistence, and replay.
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          {pillars.map(({ icon: Icon, title, body }) => (
            <article key={title} className="glass-card rounded-[2rem] p-6">
              <Icon className="mb-6 size-7 text-cyan-100" />
              <h3 className="mb-3 text-xl font-medium tracking-[-0.03em] text-white">{title}</h3>
              <p className="text-sm leading-6 text-slate-400">{body}</p>
            </article>
          ))}
        </div>
      </section>

      <section id="moonshot" className="mx-auto w-full max-w-[1500px] px-5 py-20 sm:px-8">
        <div className="moonshot-panel overflow-hidden rounded-[2.4rem]">
          <div className="grid gap-0 lg:grid-cols-[0.95fr_1.05fr]">
            <div className="p-7 sm:p-10 lg:p-12">
              <p className="eyebrow">Moonshot</p>
              <h2 className="max-w-3xl text-4xl font-semibold tracking-[-0.055em] text-white sm:text-6xl">
                A discovery loop for answers nobody has written down yet.
              </h2>
              <p className="mt-6 max-w-2xl text-base leading-8 text-slate-400">
                Moonshot turns an impossible-looking request into a research program: map the frontier,
                build rival approaches, run local experiments, falsify weak ideas, and promote only what
                survives evidence.
              </p>

              <div className="mt-7 flex flex-wrap gap-2">
                {moonshotExamples.map((item) => (
                  <span key={item} className="rounded-full border border-cyan-100/10 bg-cyan-100/[0.045] px-3 py-1.5 text-xs uppercase tracking-[0.12em] text-cyan-100/70">
                    {item}
                  </span>
                ))}
              </div>

              <div className="mt-8 grid gap-3 sm:grid-cols-2">
                {moonshotCapabilities.map(([title, body]) => (
                  <div key={title} className="rounded-2xl border border-white/[0.08] bg-white/[0.045] p-4">
                    <div className="mb-2 flex items-center gap-3 text-sm font-medium text-slate-100">
                      <Check className="size-4 text-cyan-100" />
                      {title}
                    </div>
                    <p className="text-sm leading-6 text-slate-500">{body}</p>
                  </div>
                ))}
              </div>
            </div>
            <div className="border-t border-white/[0.08] bg-black/20 p-7 sm:p-10 lg:border-l lg:border-t-0">
              <div className="rounded-[1.6rem] border border-white/[0.08] bg-[#080b12] p-5 font-mono text-xs shadow-[0_34px_90px_-62px_rgba(125,211,252,0.9)]">
                <div className="mb-6 flex items-center justify-between gap-3 text-slate-300">
                  <div className="flex items-center gap-3">
                    <TerminalSquare className="size-5 text-cyan-100" />
                    moonshot run
                  </div>
                  <span className="rounded-full border border-emerald-300/15 bg-emerald-300/10 px-3 py-1 text-[0.68rem] uppercase tracking-[0.14em] text-emerald-100/80">
                    evidence first
                  </span>
                </div>
                {timeline.map(([n, title, body], index) => (
                  <div key={n} className="relative grid grid-cols-[2.2rem_1fr] gap-4 pb-6 last:pb-0">
                    {index !== timeline.length - 1 && <div className="absolute left-[1.05rem] top-8 h-[calc(100%-1.8rem)] w-px bg-white/10" />}
                    <span className="relative z-10 grid size-8 place-items-center rounded-full border border-cyan-100/20 bg-cyan-100/10 text-cyan-100">{n}</span>
                    <div>
                      <div className="mb-1 text-sm font-semibold text-white">{title}</div>
                      <div className="leading-6 text-slate-500">{body}</div>
                    </div>
                  </div>
                ))}
                <div className="mt-2 rounded-2xl border border-white/[0.08] bg-white/[0.035] p-4">
                  <div className="mb-2 text-[0.68rem] uppercase tracking-[0.16em] text-cyan-100/60">
                    promotion rule
                  </div>
                  <p className="leading-6 text-slate-400">
                    No idea graduates because it sounds clever. It must beat the baseline,
                    survive checks, and leave a replayable trail.
                  </p>
                </div>
              </div>
            </div>
          </div>
          <div className="grid border-t border-white/[0.08] bg-white/[0.025] md:grid-cols-3">
            {moonshotProofs.map(([title, body]) => (
              <div key={title} className="border-white/[0.08] p-6 first:border-0 md:border-l lg:p-8">
                <div className="mb-3 text-sm font-semibold text-white">{title}</div>
                <p className="text-sm leading-6 text-slate-500">{body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto w-full max-w-[1500px] px-5 py-20 sm:px-8">
        <div className="mb-8 flex flex-col justify-between gap-5 lg:flex-row lg:items-end">
          <div>
            <p className="eyebrow">Model agnostic</p>
            <h2 className="max-w-3xl text-4xl font-semibold tracking-[-0.055em] text-white sm:text-6xl">
              Small models should still stand a chance.
            </h2>
          </div>
          <p className="max-w-lg text-base leading-7 text-slate-400">
            Labrynn adapts the handoff, context, tool schema, and state package to the model you choose.
          </p>
        </div>

        <div className="grid gap-4 lg:grid-cols-3">
          {modelModes.map(([model, title, body]) => (
            <article key={model} className="glass-card rounded-[2rem] p-7">
              <div className="mb-7 flex items-center justify-between">
                <span className="font-mono text-4xl font-semibold tracking-[-0.08em] text-white">{model}</span>
                <Cpu className="size-6 text-slate-500" />
              </div>
              <h3 className="mb-3 text-2xl font-medium tracking-[-0.04em] text-white">{title}</h3>
              <p className="text-sm leading-6 text-slate-400">{body}</p>
            </article>
          ))}
        </div>

      </section>

      <section id="access" className="mx-auto w-full max-w-[1500px] px-5 py-20 pb-28 sm:px-8">
        <div className="cta-panel overflow-hidden rounded-[2.4rem]">
          <div className="grid gap-0 lg:grid-cols-[1fr_0.9fr]">
            <div className="p-7 sm:p-10 lg:p-12">
              <p className="eyebrow">Access</p>
              <h2 className="max-w-3xl text-4xl font-semibold tracking-[-0.055em] text-white sm:text-6xl">
                Built for researchers who need answers they can defend.
              </h2>
              <p className="mt-6 max-w-2xl text-base leading-8 text-slate-400">
                Use it to reproduce papers, audit prior results, run local experiments, build datasets,
                compare models, and turn successful investigations into reusable research workflows.
              </p>
              <p className="mt-5 text-sm leading-6 text-slate-500">
                Founder email:{" "}
                <a href="mailto:onkar@labrynn.com" className="text-cyan-100 transition hover:text-white">
                  onkar@labrynn.com
                </a>
              </p>
              <div className="mt-8 flex flex-wrap gap-2">
                {guarantees.map((item) => (
                  <span key={item} className="rounded-full border border-white/[0.08] bg-white/[0.055] px-4 py-2 text-sm text-slate-300">
                    {item}
                  </span>
                ))}
              </div>
            </div>
            <div className="border-t border-white/[0.08] bg-black/20 p-5 sm:p-7 lg:border-l lg:border-t-0">
              <div className="mb-4 flex items-center gap-3 px-1">
                <DatabaseZap className="size-5 text-cyan-100" />
                <span className="font-mono text-sm text-slate-300">request access</span>
              </div>
              <div className="mb-4 grid grid-cols-2 rounded-2xl border border-white/[0.08] bg-white/[0.035] p-1">
                {accessAudiences.map((audience, index) => (
                  <button
                    key={audience.title}
                    type="button"
                    onClick={() => {
                      setActiveAccessAudience(index);
                      setAccessStatus({ state: "idle", message: "" });
                    }}
                    className={`rounded-[0.9rem] px-3 py-2 text-sm font-medium transition ${
                      activeAccessAudience === index
                        ? "bg-white text-[#050711] shadow-[0_12px_30px_-18px_rgba(255,255,255,0.8)]"
                        : "text-slate-400 hover:bg-white/[0.06] hover:text-slate-100"
                    }`}
                  >
                    {audience.title}
                  </button>
                ))}
              </div>
              <form
                onSubmit={handleAccessSubmit}
                className="rounded-[1.65rem] border border-white/[0.08] bg-[#080b12] p-5"
              >
                <div className="mb-5">
                  <h3 className="text-xl font-medium tracking-[-0.03em] text-white">{selectedAccessAudience.title}</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-500">{selectedAccessAudience.body}</p>
                </div>
                <div className="grid gap-3">
                  {selectedAccessAudience.fields.map((field) => (
                    <label key={field.name} className="grid gap-1.5 text-xs uppercase tracking-[0.14em] text-slate-500">
                      {field.label}
                      <textarea
                        name={field.name}
                        rows={field.rows}
                        required={field.name !== "location"}
                        className="min-h-11 resize-none rounded-2xl border border-white/[0.08] bg-white/[0.045] px-4 py-3 text-sm normal-case tracking-normal text-slate-100 outline-none transition placeholder:text-slate-600 focus:border-cyan-100/35 focus:bg-white/[0.07]"
                        placeholder={field.label}
                      />
                    </label>
                  ))}
                </div>
                {accessStatus.message && (
                  <p
                    className={`mt-4 rounded-2xl border px-4 py-3 text-sm leading-6 ${
                      accessStatus.state === "error"
                        ? "border-rose-300/20 bg-rose-300/10 text-rose-100"
                        : accessStatus.state === "already"
                          ? "border-amber-200/20 bg-amber-200/10 text-amber-50"
                        : "border-cyan-100/15 bg-cyan-100/10 text-cyan-50"
                    }`}
                  >
                    {accessStatus.message}
                  </p>
                )}
                <button
                  type="submit"
                  disabled={accessStatus.state === "submitting"}
                  className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-2xl bg-white px-5 py-3 text-sm font-semibold text-[#050711] transition hover:bg-cyan-100 disabled:cursor-wait disabled:opacity-70"
                >
                  {accessStatus.state === "submitting" ? "Sending…" : selectedAccessAudience.cta}
                  <ArrowRight className="size-4" />
                </button>
              </form>
            </div>
          </div>
        </div>
      </section>

      <footer className="border-t border-white/[0.08] px-5 py-8 sm:px-8">
        <div className="mx-auto flex max-w-[1500px] flex-col justify-between gap-4 text-sm text-slate-500 sm:flex-row sm:items-center">
          <div className="flex items-center gap-3">
            <LogoMark />
            <span className="font-medium uppercase tracking-[0.18em] text-slate-300">Labrynn</span>
          </div>
          <div className="flex items-center gap-3">
            <span>Local-first autonomous research environment</span>
          </div>
        </div>
      </footer>
    </main>
  );
}
