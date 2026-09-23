"use client";

import Image from "next/image";
import { motion } from "framer-motion";
import {
  ArrowRight,
  Check,
  Database,
  GitBranch,
  Lock,
  MemoryStick,
  Play,
  ShieldCheck,
  TerminalSquare,
} from "lucide-react";

const surfaces = [
  ["Ask", "Start with a question, a file, a paper, or a hypothesis. Labrynn keeps the workspace local and records what it touches."],
  ["Run", "Tools execute inside a bounded harness. Failed calls, retries, artifacts, and measurements stay visible."],
  ["Verify", "Claims are checked against recorded evidence. Unsupported text is withheld instead of polished."],
  ["Reuse", "When work is complete, save it as a repeatable pipeline and run it again without model drift."],
];

const guarantees = [
  "Local-first workspace",
  "Evidence-linked answers",
  "Durable run graph",
  "Measured artifacts",
  "Model-agnostic adapters",
  "Repeatable pipelines",
];

const tour = [
  ["Investigation", "A workspace that remembers the work.", "/product-investigate.png"],
  ["Execution", "Every result comes from a recorded run.", "/product-live-run.png"],
  ["Evaluation", "Models are tested against baselines before they are trusted.", "/product-model-experiments.png"],
  ["Replay", "Finished work becomes a deterministic pipeline.", "/product-pipeline.png"],
];

const metrics = [
  ["Memory", "4.8 / 16.0 GB"],
  ["CPU", "10 cores · 18%"],
  ["Sandbox", "1 GB · 30s cap"],
];

export default function Home() {
  return (
    <main className="min-h-screen overflow-hidden bg-[#05060a] text-slate-100">
      <div className="fixed inset-0 -z-10 bg-[radial-gradient(circle_at_18%_8%,rgba(92,130,255,0.20),transparent_34%),radial-gradient(circle_at_82%_0%,rgba(97,235,255,0.12),transparent_32%),linear-gradient(180deg,#090b12_0%,#05060a_58%,#030306_100%)]" />
      <div className="grid-bg fixed inset-0 -z-10 opacity-[0.28]" />

      <header className="sticky top-0 z-50 border-b border-white/[0.08] bg-[#090b12]/75 backdrop-blur-2xl">
        <nav className="mx-auto flex h-16 w-full max-w-7xl items-center justify-between px-5 sm:px-8">
          <a href="#" className="flex items-center gap-3">
            <span className="relative grid size-8 place-items-center rounded-xl border border-white/10 bg-white/[0.06] shadow-[0_0_34px_rgba(125,173,255,0.18)]">
              <Image src="/logo.png" alt="" width={20} height={20} className="object-contain" priority />
            </span>
            <span className="text-sm font-semibold uppercase tracking-[0.18em]">Labrynn</span>
          </a>

          <div className="hidden items-center gap-8 text-[0.72rem] uppercase tracking-[0.16em] text-slate-400 lg:flex">
            <a className="transition hover:text-white" href="#product">Product</a>
            <a className="transition hover:text-white" href="#system">System</a>
            <a className="transition hover:text-white" href="#access">Access</a>
          </div>

          <a
            href="#access"
            className="rounded-full border border-white/12 bg-white/[0.07] px-4 py-2 text-[0.72rem] font-medium uppercase tracking-[0.14em] text-slate-200 transition hover:border-white/25 hover:bg-white/[0.12]"
          >
            Request access
          </a>
        </nav>
      </header>

      <section className="mx-auto grid min-h-[calc(100vh-4rem)] w-full max-w-7xl grid-cols-1 items-center gap-10 px-5 py-16 sm:px-8 lg:grid-cols-[0.92fr_1.08fr] lg:py-20">
        <div>
          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, ease: [0.16, 1, 0.3, 1] }}
            className="mb-6 inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.05] px-3 py-1.5 text-xs text-slate-300"
          >
            <span className="size-1.5 rounded-full bg-cyan-300 shadow-[0_0_18px_rgba(103,232,249,0.9)]" />
            Local research harness
          </motion.div>

          <motion.h1
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.75, delay: 0.08, ease: [0.16, 1, 0.3, 1] }}
            className="max-w-3xl text-5xl font-semibold tracking-[-0.055em] text-white sm:text-6xl lg:text-7xl"
          >
            Research that can show its work.
          </motion.h1>

          <motion.p
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.75, delay: 0.16, ease: [0.16, 1, 0.3, 1] }}
            className="mt-6 max-w-2xl text-lg leading-8 text-slate-400"
          >
            Labrynn plans, runs, verifies, remembers, and replays research work from evidence.
            It is built for people who need trusted answers, not polished guesses.
          </motion.p>

          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.75, delay: 0.24, ease: [0.16, 1, 0.3, 1] }}
            className="mt-9 flex flex-col gap-3 sm:flex-row"
          >
            <a className="inline-flex items-center justify-center gap-2 rounded-2xl bg-slate-100 px-5 py-3 text-sm font-semibold text-[#07080d] transition hover:bg-white" href="#access">
              Request access
              <ArrowRight className="size-4" />
            </a>
            <a className="inline-flex items-center justify-center gap-2 rounded-2xl border border-white/12 bg-white/[0.055] px-5 py-3 text-sm font-medium text-slate-200 transition hover:border-white/25 hover:bg-white/[0.1]" href="#product">
              See the system
              <Play className="size-4" />
            </a>
          </motion.div>
        </div>

        <motion.div
          initial={{ opacity: 0, scale: 0.97, y: 18 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          transition={{ duration: 0.9, delay: 0.1, ease: [0.16, 1, 0.3, 1] }}
          className="relative"
        >
          <div className="absolute -inset-8 rounded-[3rem] bg-cyan-400/10 blur-3xl" />
          <div className="premium-panel relative overflow-hidden rounded-[2rem] p-3">
            <div className="flex items-center justify-between border-b border-white/10 px-4 py-3">
              <div className="flex items-center gap-2">
                <span className="size-2.5 rounded-full bg-rose-400" />
                <span className="size-2.5 rounded-full bg-amber-300" />
                <span className="size-2.5 rounded-full bg-emerald-300" />
              </div>
              <div className="hidden gap-5 text-xs text-slate-500 sm:flex">
                {metrics.map(([label, value]) => (
                  <span key={label}>{label} <span className="font-mono text-slate-300">{value}</span></span>
                ))}
              </div>
            </div>
            <div className="grid gap-3 p-3 lg:grid-cols-[0.72fr_1.28fr]">
              <div className="rounded-2xl border border-white/10 bg-black/20 p-4">
                <div className="mb-4 text-xs uppercase tracking-[0.16em] text-slate-500">Workspace</div>
                {["research_direction.labrynn", "findings.labrynn", "evidence.labrynn", "population.csv"].map((item) => (
                  <div key={item} className="mb-3 flex items-center gap-2 text-sm text-slate-300">
                    <Database className="size-4 text-slate-500" />
                    <span className="truncate">{item}</span>
                  </div>
                ))}
              </div>
              <div className="rounded-2xl border border-white/10 bg-[#111520]/80 p-5">
                <div className="mb-5 flex items-center justify-between">
                  <span className="text-sm font-medium text-white">Ask Labrynn to investigate anything.</span>
                  <span className="rounded-full bg-emerald-400/10 px-2.5 py-1 text-xs text-emerald-200">grounded</span>
                </div>
                <div className="space-y-3">
                  <div className="ml-auto w-fit max-w-[82%] rounded-2xl border border-white/10 bg-white/[0.08] px-4 py-3 text-sm text-slate-200">
                    Show the population rise from 2016 to 2026.
                  </div>
                  <div className="w-fit max-w-[88%] rounded-2xl border border-white/10 bg-black/20 px-4 py-3 text-sm leading-6 text-slate-300">
                    Done — measured Population by Year from the attached dataset and rendered it as a chart.
                  </div>
                </div>
                <div className="mt-6 rounded-2xl border border-white/10 bg-black/25 p-4">
                  <div className="mb-4 flex items-center justify-between text-xs text-slate-500">
                    <span>Population by Year</span>
                    <span>measured artifact</span>
                  </div>
                  <div className="flex h-40 items-end gap-2">
                    {[42, 47, 51, 57, 61, 66, 72, 78, 84, 91, 98].map((height, index) => (
                      <div key={height} className="flex flex-1 flex-col items-center gap-2">
                        <div className="w-full rounded-t-md bg-gradient-to-t from-cyan-500/45 to-cyan-200/90" style={{ height: `${height}%` }} />
                        {index % 2 === 0 && <span className="text-[0.58rem] text-slate-600">{2016 + index}</span>}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </motion.div>
      </section>

      <section id="product" className="mx-auto w-full max-w-7xl px-5 py-16 sm:px-8">
        <div className="mb-10 flex flex-col justify-between gap-5 border-b border-white/10 pb-6 lg:flex-row lg:items-end">
          <div>
            <p className="mb-3 text-xs uppercase tracking-[0.18em] text-cyan-200/70">Product</p>
            <h2 className="max-w-2xl text-3xl font-semibold tracking-[-0.04em] text-white sm:text-5xl">
              The interface is a control room, not a chat skin.
            </h2>
          </div>
          <p className="max-w-md text-sm leading-6 text-slate-400">
            Every pane exists to expose state: files, evidence, tools, artifacts, gates, and replayable work.
          </p>
        </div>

        <div className="grid gap-4 lg:grid-cols-4">
          {tour.map(([label, title, image]) => (
            <article key={label} className="premium-panel group overflow-hidden rounded-[1.6rem] p-3">
              <div className="relative aspect-[1.25] overflow-hidden rounded-[1.15rem] border border-white/10 bg-black/25">
                <Image src={image} alt="" fill className="object-cover object-left-top opacity-90 transition duration-500 group-hover:scale-[1.03]" />
              </div>
              <div className="p-3">
                <div className="mb-2 text-xs uppercase tracking-[0.16em] text-slate-500">{label}</div>
                <h3 className="text-lg font-medium leading-6 text-white">{title}</h3>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section id="system" className="mx-auto grid w-full max-w-7xl gap-4 px-5 py-16 sm:px-8 lg:grid-cols-[0.85fr_1.15fr]">
        <div className="premium-panel rounded-[1.8rem] p-6 sm:p-8">
          <p className="mb-3 text-xs uppercase tracking-[0.18em] text-cyan-200/70">System</p>
          <h2 className="text-3xl font-semibold tracking-[-0.04em] text-white sm:text-5xl">
            Strong harness first. Better models become extra leverage.
          </h2>
          <p className="mt-5 text-sm leading-7 text-slate-400">
            Labrynn makes deterministic parts explicit: storage, execution, verification, artifact generation, replay, and recovery.
            The model helps decide what to try next.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          {surfaces.map(([title, body]) => (
            <article key={title} className="rounded-[1.6rem] border border-white/10 bg-white/[0.045] p-6">
              <h3 className="mb-3 text-xl font-medium text-white">{title}</h3>
              <p className="text-sm leading-6 text-slate-400">{body}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="mx-auto w-full max-w-7xl px-5 py-16 sm:px-8">
        <div className="grid gap-4 md:grid-cols-3">
          {[
            [Lock, "Private by default", "Workspaces live locally unless you choose otherwise."],
            [ShieldCheck, "Evidence before polish", "The system withholds claims it cannot support."],
            [GitBranch, "Reproducible paths", "Finished work can be replayed on new data."],
          ].map(([Icon, title, body]) => (
            <article key={String(title)} className="premium-panel rounded-[1.6rem] p-6">
              <Icon className="mb-5 size-6 text-cyan-200" />
              <h3 className="mb-3 text-xl font-medium text-white">{String(title)}</h3>
              <p className="text-sm leading-6 text-slate-400">{String(body)}</p>
            </article>
          ))}
        </div>
      </section>

      <section id="access" className="mx-auto w-full max-w-7xl px-5 py-16 pb-24 sm:px-8">
        <div className="premium-panel overflow-hidden rounded-[2rem]">
          <div className="grid gap-0 lg:grid-cols-[1.1fr_0.9fr]">
            <div className="p-7 sm:p-10">
              <p className="mb-3 text-xs uppercase tracking-[0.18em] text-cyan-200/70">Access</p>
              <h2 className="max-w-2xl text-3xl font-semibold tracking-[-0.04em] text-white sm:text-5xl">
                Built for serious local research.
              </h2>
              <p className="mt-5 max-w-xl text-sm leading-7 text-slate-400">
                Use the demo when you want the product story. Use the app when you want to test the harness.
              </p>
              <div className="mt-8 flex flex-wrap gap-2">
                {guarantees.map((item) => (
                  <span key={item} className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.055] px-3 py-2 text-sm text-slate-300">
                    <Check className="size-3.5 text-cyan-200" />
                    {item}
                  </span>
                ))}
              </div>
            </div>
            <div className="border-t border-white/10 bg-black/20 p-7 sm:p-10 lg:border-l lg:border-t-0">
              <div className="rounded-[1.4rem] border border-white/10 bg-[#0c1018] p-5">
                <div className="mb-5 flex items-center gap-3">
                  <TerminalSquare className="size-5 text-cyan-200" />
                  <span className="font-mono text-sm text-slate-300">labrynn status</span>
                </div>
                <div className="space-y-3 font-mono text-xs text-slate-400">
                  <div className="flex justify-between"><span>backend</span><span className="text-emerald-300">ready</span></div>
                  <div className="flex justify-between"><span>frontend</span><span className="text-emerald-300">ready</span></div>
                  <div className="flex justify-between"><span>memory</span><span>local</span></div>
                  <div className="flex justify-between"><span>sandbox</span><span>bounded</span></div>
                </div>
              </div>
              <a href="mailto:hello@labrynn.local" className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-2xl bg-white px-5 py-3 text-sm font-semibold text-[#07080d] transition hover:bg-slate-200">
                Request access
                <ArrowRight className="size-4" />
              </a>
            </div>
          </div>
        </div>
      </section>

      <footer className="border-t border-white/10 px-5 py-8 sm:px-8">
        <div className="mx-auto flex max-w-7xl flex-col justify-between gap-4 text-sm text-slate-500 sm:flex-row sm:items-center">
          <div className="flex items-center gap-3">
            <Image src="/logo.png" alt="" width={22} height={22} />
            <span className="font-medium uppercase tracking-[0.16em] text-slate-300">Labrynn</span>
          </div>
          <div className="flex items-center gap-4">
            <MemoryStick className="size-4" />
            <span>local-first research harness</span>
          </div>
        </div>
      </footer>
    </main>
  );
}
