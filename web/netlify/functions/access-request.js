const nodemailer = require("nodemailer");

const BRAND = {
  founderEmail: "onkar@labrynn.com",
  product: "Labrynn",
  background: "#03040a",
  panel: "#080b12",
  panelSoft: "#101725",
  border: "rgba(255,255,255,0.12)",
  cyan: "#a5f3fc",
  green: "#a7f3d0",
  text: "#f8fafc",
  muted: "#94a3b8",
};

const AUDIENCE_CONFIG = {
  early_access: {
    label: "Early access",
    subject: "Labrynn early access request",
    required: ["email", "use_case"],
    allowed: ["email", "use_case"],
  },
  founding_engineers: {
    label: "Founding engineers",
    subject: "Labrynn founding engineer interest",
    required: ["name", "email", "github", "systems", "labrynn", "why"],
    allowed: ["name", "email", "location", "github", "systems", "labrynn", "why"],
  },
};

const json = (statusCode, body) => ({
  statusCode,
  headers: {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": process.env.ACCESS_REQUEST_ORIGIN || "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
  },
  body: JSON.stringify(body),
});

const clean = (value) => String(value || "").trim().slice(0, 6000);

const normalizeEmail = (value) => clean(value).toLowerCase();

const isEmail = (value) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);

const escapeHtml = (value) =>
  clean(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

function supabaseConfig() {
  const supabaseUrl = process.env.SUPABASE_URL;
  const supabaseKey = process.env.SUPABASE_SERVICE_ROLE_KEY || process.env.SUPABASE_ANON_KEY;

  if (!supabaseUrl || !supabaseKey) {
    return null;
  }

  return {
    baseUrl: supabaseUrl.replace(/\/$/, ""),
    key: supabaseKey,
    accessTable: process.env.SUPABASE_ACCESS_REQUESTS_TABLE || "access_requests",
    queueTable: process.env.SUPABASE_EMAIL_QUEUE_TABLE || "email_queue",
  };
}

async function supabaseFetch(path, options = {}) {
  const config = supabaseConfig();
  if (!config) {
    return { skipped: true, reason: "Supabase environment is not configured." };
  }

  const response = await fetch(`${config.baseUrl}/rest/v1/${path}`, {
    ...options,
    headers: {
      apikey: config.key,
      Authorization: `Bearer ${config.key}`,
      ...(options.headers || {}),
    },
  });

  return { skipped: false, response, config };
}

function renderFieldRows({ audience, payload }) {
  return audience.allowed
    .map((key) => {
      const value = escapeHtml(payload[key] || "—").replace(/\n/g, "<br />");
      return `
        <tr>
          <td style="padding:14px 0;border-bottom:1px solid rgba(255,255,255,0.08);color:${BRAND.muted};font:12px ui-monospace,SFMono-Regular,Menlo,monospace;text-transform:uppercase;letter-spacing:0.12em;vertical-align:top;width:34%;">${escapeHtml(key.replace(/_/g, " "))}</td>
          <td style="padding:14px 0;border-bottom:1px solid rgba(255,255,255,0.08);color:${BRAND.text};font:14px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;line-height:1.65;">${value}</td>
        </tr>`;
    })
    .join("");
}

function emailShell({ eyebrow, title, body, badge, children = "" }) {
  return `<!doctype html>
<html>
  <body style="margin:0;background:${BRAND.background};padding:32px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:${BRAND.text};">
    <div style="display:none;max-height:0;overflow:hidden;color:transparent;opacity:0;">${escapeHtml(body)}</div>
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:720px;margin:0 auto;border-collapse:collapse;">
      <tr>
        <td style="padding:1px;border-radius:34px;background:linear-gradient(135deg,rgba(165,243,252,0.36),rgba(255,255,255,0.08),rgba(167,243,208,0.2));">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;border-radius:33px;overflow:hidden;background:radial-gradient(circle at 12% 0%,rgba(125,211,252,0.18),transparent 34%),linear-gradient(180deg,rgba(255,255,255,0.08),rgba(255,255,255,0.025)),${BRAND.panel};">
            <tr>
              <td style="padding:34px 34px 24px;">
                <div style="display:inline-block;margin-bottom:22px;border:1px solid rgba(165,243,252,0.18);border-radius:999px;background:rgba(165,243,252,0.07);padding:8px 13px;color:${BRAND.cyan};font:700 11px ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:0.18em;text-transform:uppercase;">${escapeHtml(eyebrow)}</div>
                <h1 style="margin:0;color:white;font-size:38px;line-height:0.96;letter-spacing:-0.055em;font-weight:700;">${escapeHtml(title)}</h1>
                <p style="margin:22px 0 0;color:${BRAND.muted};font-size:16px;line-height:1.75;">${escapeHtml(body)}</p>
                ${badge ? `<div style="margin-top:24px;display:inline-block;border:1px solid rgba(167,243,208,0.18);border-radius:18px;background:rgba(167,243,208,0.08);padding:12px 15px;color:${BRAND.green};font-size:13px;font-weight:650;">${escapeHtml(badge)}</div>` : ""}
              </td>
            </tr>
            ${children ? `<tr><td style="padding:0 34px 34px;">${children}</td></tr>` : ""}
            <tr>
              <td style="padding:22px 34px;border-top:1px solid rgba(255,255,255,0.08);background:rgba(0,0,0,0.18);color:#64748b;font:12px ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:0.08em;text-transform:uppercase;">
                Labrynn · local-first research harness · ${BRAND.founderEmail}
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>`;
}

function buildEmailText({ audience, payload, submittedAt }) {
  const lines = [
    `Labrynn ${audience.label} request`,
    `Submitted: ${submittedAt}`,
    "",
    ...audience.allowed.map((key) => `${key}: ${payload[key] || "—"}`),
  ];

  return lines.join("\n");
}

function buildAdminEmail({ audience, payload, submittedAt }) {
  const rows = renderFieldRows({ audience, payload });
  const html = emailShell({
    eyebrow: "New request",
    title: `${audience.label} submission`,
    body: `A new ${audience.label.toLowerCase()} form was submitted from the Labrynn website.`,
    badge: `Submitted ${submittedAt}`,
    children: `<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;border:1px solid rgba(255,255,255,0.08);border-radius:22px;background:rgba(255,255,255,0.035);padding:6px 18px;">${rows}</table>`,
  });

  return {
    subject: audience.subject,
    text: buildEmailText({ audience, payload, submittedAt }),
    html,
  };
}

function buildEarlyAccessEmail() {
  return {
    subject: "You’re on the Labrynn early access list",
    text: "Thanks for signing up for Labrynn early access. You are on the list, and we will reach out when your slot is ready.",
    html: emailShell({
      eyebrow: "Early access",
      title: "You’re on the list.",
      body: "Thanks for signing up for Labrynn early access. We’re bringing in people carefully so the product stays useful, grounded, and reliable from the first real workflows.",
      badge: "We’ll reach out when your slot is ready.",
      children: `<div style="border:1px solid rgba(255,255,255,0.08);border-radius:22px;background:rgba(255,255,255,0.035);padding:18px;color:${BRAND.muted};font-size:14px;line-height:1.7;">In the meantime, keep the research task, dataset, paper, or workflow you want Labrynn to attack first. The best early users will shape the harness.</div>`,
    }),
  };
}

function buildFoundingEngineerEmail() {
  return {
    subject: "Thanks for applying to build Labrynn",
    text: "Thanks for applying as a founding engineer. Please reply to this email with your resume or CV attached, plus anything you think shows your strongest work.",
    html: emailShell({
      eyebrow: "Founding engineer",
      title: "Thanks for applying to build Labrynn.",
      body: "I read founding engineer applications personally. If your background fits what Labrynn needs next, I’ll reach out with a deeper conversation.",
      badge: "Please reply with your resume or CV attached.",
      children: `<div style="border:1px solid rgba(255,255,255,0.08);border-radius:22px;background:rgba(255,255,255,0.035);padding:18px;color:${BRAND.muted};font-size:14px;line-height:1.7;">Helpful extras: GitHub, papers, systems work, agent harnesses, infra, ML tooling, or any difficult thing you have built end to end.</div>`,
    }),
  };
}

function buildAlreadyAppliedEmail() {
  return {
    subject: "You’re already on the Labrynn list",
    text: "We remember you. You are not forgotten. You have already applied, and we will reach out to you soon.",
    html: emailShell({
      eyebrow: "Already received",
      title: "We remember you.",
      body: "You are not forgotten. Your earlier Labrynn request is already on the list, so there is nothing else you need to submit right now.",
      badge: "You have already applied — we will reach out to you soon.",
      children: `<div style="border:1px solid rgba(255,255,255,0.08);border-radius:22px;background:rgba(255,255,255,0.035);padding:18px;color:${BRAND.muted};font-size:14px;line-height:1.7;">If something important changed, reply directly to this email with the update. Otherwise, you are still in the queue.</div>`,
    }),
  };
}

function buildUserEmail({ audienceKey, already }) {
  if (already) {
    return buildAlreadyAppliedEmail();
  }

  if (audienceKey === "founding_engineers") {
    return buildFoundingEngineerEmail();
  }

  return buildEarlyAccessEmail();
}

async function saveToSupabase(record) {
  const config = supabaseConfig();
  if (!config) {
    return { skipped: true, reason: "Supabase environment is not configured." };
  }

  const existingResult = await supabaseFetch(
    `${config.accessTable}?email=eq.${encodeURIComponent(record.email)}&select=email&limit=1`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
    },
  );

  if (existingResult.skipped) {
    return existingResult;
  }

  const existing = existingResult.response;
  if (!existing.ok) {
    const details = await existing.text();
    throw new Error(`Supabase duplicate check failed: ${existing.status} ${details}`);
  }

  const rows = await existing.json();
  if (Array.isArray(rows) && rows.length > 0) {
    return { skipped: false, already: true };
  }

  const insertResult = await supabaseFetch(config.accessTable, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Prefer: "return=minimal",
    },
    body: JSON.stringify(record),
  });

  if (insertResult.skipped) {
    return insertResult;
  }

  const response = insertResult.response;
  if (!response.ok) {
    if (response.status === 409) {
      return { skipped: false, already: true };
    }

    const details = await response.text();
    throw new Error(`Supabase insert failed: ${response.status} ${details}`);
  }

  return { skipped: false, already: false };
}

function createTransport() {
  const host = process.env.SMTP_HOST;
  const user = process.env.SMTP_USER;
  const pass = process.env.SMTP_PASS;
  const port = Number(process.env.SMTP_PORT || 587);
  const secure = String(process.env.SMTP_SECURE || "").toLowerCase() === "true" || port === 465;
  const from = process.env.SMTP_FROM || user;
  const adminTo = process.env.SMTP_TO || process.env.FOUNDER_EMAIL || BRAND.founderEmail;

  if (!host || !user || !pass || !from) {
    return { skipped: true, reason: "SMTP environment is not configured." };
  }

  return {
    skipped: false,
    from,
    adminTo,
    transporter: nodemailer.createTransport({
      host,
      port,
      secure,
      auth: { user, pass },
    }),
  };
}

function queueRecord({ accessRequestEmail, recipient, recipientKind, template, mail }) {
  return {
    access_request_email: accessRequestEmail,
    recipient,
    recipient_kind: recipientKind,
    template,
    subject: mail.subject,
    text_body: mail.text,
    html_body: mail.html,
    status: "pending",
  };
}

function buildQueueRecords({ audienceKey, audience, payload, submittedAt, already }) {
  const userMail = buildUserEmail({ audienceKey, already });
  const records = [
    queueRecord({
      accessRequestEmail: payload.email,
      recipient: payload.email,
      recipientKind: "user",
      template: already ? "already_applied" : audienceKey,
      mail: userMail,
    }),
  ];

  if (!already) {
    const adminMail = buildAdminEmail({ audience, payload, submittedAt });
    const adminTo = process.env.SMTP_TO || process.env.FOUNDER_EMAIL || BRAND.founderEmail;
    records.push(
      queueRecord({
        accessRequestEmail: payload.email,
        recipient: adminTo,
        recipientKind: "admin",
        template: `${audienceKey}_admin`,
        mail: adminMail,
      }),
    );
  }

  return records;
}

async function enqueueEmails(records) {
  const config = supabaseConfig();
  if (!config) {
    return { skipped: true, reason: "Supabase environment is not configured." };
  }

  const result = await supabaseFetch(config.queueTable, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Prefer: "return=representation",
    },
    body: JSON.stringify(records),
  });

  if (result.skipped) {
    return result;
  }

  if (!result.response.ok) {
    const details = await result.response.text();
    throw new Error(`Supabase email queue insert failed: ${result.response.status} ${details}`);
  }

  return { skipped: false, queued: await result.response.json() };
}

async function updateQueueItem(id, patch) {
  const config = supabaseConfig();
  if (!config) {
    return { skipped: true, reason: "Supabase environment is not configured." };
  }

  const result = await supabaseFetch(`${config.queueTable}?id=eq.${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      Prefer: "return=minimal",
    },
    body: JSON.stringify(patch),
  });

  if (result.skipped) {
    return result;
  }

  if (!result.response.ok) {
    const details = await result.response.text();
    throw new Error(`Supabase email queue update failed: ${result.response.status} ${details}`);
  }

  return { skipped: false };
}

async function processEmailQueue({ limit = 10 } = {}) {
  const config = supabaseConfig();
  if (!config) {
    return { skipped: true, processed: 0, sent: 0, failed: 0, reason: "Supabase environment is not configured." };
  }

  const select = [
    "id",
    "recipient",
    "subject",
    "text_body",
    "html_body",
    "attempts",
  ].join(",");
  const result = await supabaseFetch(
    `${config.queueTable}?status=eq.pending&next_attempt_at=lte.${encodeURIComponent(new Date().toISOString())}&select=${select}&order=created_at.asc&limit=${limit}`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
    },
  );

  if (result.skipped) {
    return { ...result, processed: 0, sent: 0, failed: 0 };
  }

  if (!result.response.ok) {
    const details = await result.response.text();
    throw new Error(`Supabase email queue read failed: ${result.response.status} ${details}`);
  }

  const pending = await result.response.json();
  if (!Array.isArray(pending) || pending.length === 0) {
    return { skipped: false, processed: 0, sent: 0, failed: 0 };
  }

  const transport = createTransport();
  if (transport.skipped) {
    return { ...transport, processed: 0, sent: 0, failed: 0 };
  }

  let sent = 0;
  let failed = 0;

  for (const item of pending) {
    const attempts = Number(item.attempts || 0) + 1;
    await updateQueueItem(item.id, {
      attempts,
      last_attempt_at: new Date().toISOString(),
    });

    try {
      await transport.transporter.sendMail({
        from: transport.from,
        to: item.recipient,
        replyTo: transport.adminTo,
        subject: item.subject,
        text: item.text_body,
        html: item.html_body,
      });
      await updateQueueItem(item.id, {
        status: "sent",
        sent_at: new Date().toISOString(),
        last_error: null,
      });
      sent += 1;
    } catch (error) {
      const nextAttemptMs = Math.min(60, 2 ** Math.min(attempts, 6)) * 60 * 1000;
      await updateQueueItem(item.id, {
        status: attempts >= 8 ? "failed" : "pending",
        last_error: error instanceof Error ? error.message.slice(0, 2000) : String(error).slice(0, 2000),
        next_attempt_at: new Date(Date.now() + nextAttemptMs).toISOString(),
      });
      failed += 1;
    }
  }

  return { skipped: false, processed: pending.length, sent, failed };
}

async function enqueueAndProcessEmails(args) {
  const records = buildQueueRecords(args);
  const queued = await enqueueEmails(records);
  if (queued.skipped) {
    return queued;
  }

  try {
    const processed = await processEmailQueue({ limit: Math.max(records.length, 10) });
    return { skipped: false, queued: queued.queued.length, processed };
  } catch (error) {
    console.error(error);
    return { skipped: false, queued: queued.queued.length, processed: { sent: 0, failed: 0 } };
  }
}

exports.handler = async (event) => {
  if (event.httpMethod === "OPTIONS") {
    return json(204, {});
  }

  if (event.httpMethod !== "POST") {
    return json(405, { ok: false, message: "Method not allowed." });
  }

  try {
    const body = JSON.parse(event.body || "{}");
    const audienceKey = clean(body.audience);
    const audience = AUDIENCE_CONFIG[audienceKey];

    if (!audience) {
      return json(400, { ok: false, message: "Choose a valid request type." });
    }

    const payload = Object.fromEntries(
      audience.allowed.map((key) => [key, clean(body[key])]),
    );
    payload.email = normalizeEmail(payload.email);

    const missing = audience.required.filter((key) => !payload[key]);
    if (missing.length) {
      return json(400, { ok: false, message: `Missing: ${missing.join(", ")}.` });
    }

    if (!isEmail(payload.email)) {
      return json(400, { ok: false, message: "Enter a valid email address." });
    }

    const submittedAt = new Date().toISOString();
    const record = {
      audience: audienceKey,
      name: payload.name || null,
      email: payload.email,
      payload,
      source: "labrynn-web",
      user_agent: event.headers["user-agent"] || null,
      created_at: submittedAt,
    };

    const supabaseResult = await saveToSupabase(record);

    if (supabaseResult.skipped) {
      return json(500, {
        ok: false,
        message: "Request endpoint is missing Supabase configuration.",
      });
    }

    if (supabaseResult.already) {
      const mailResult = await enqueueAndProcessEmails({ audienceKey, audience, payload, submittedAt, already: true });
      if (mailResult.skipped) {
        console.error(mailResult.reason);
      }

      return json(200, {
        ok: true,
        already: true,
        message: "You are already on the list. You have already applied — we will reach out to you soon.",
      });
    }

    const mailResult = await enqueueAndProcessEmails({ audienceKey, audience, payload, submittedAt });
    if (mailResult.skipped) {
      console.error(mailResult.reason);
    }

    return json(200, { ok: true, message: "Request received. I’ll reach out soon." });
  } catch (error) {
    console.error(error);
    return json(500, { ok: false, message: "Could not submit request. Email onkar@labrynn.com directly." });
  }
};

exports.processEmailQueue = processEmailQueue;

exports.__templates = {
  buildAdminEmail,
  buildEarlyAccessEmail,
  buildFoundingEngineerEmail,
  buildAlreadyAppliedEmail,
};
