This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Netlify

The repository root contains `netlify.toml`. Netlify should use:

- Base directory: `web`
- Build command: `npm run build`
- Publish directory: `out`
- Functions directory: `netlify/functions`

Access requests submit to `/.netlify/functions/access-request`, which writes to Supabase and queues SMTP email.
Create the Supabase table with `supabase.sql`, then add the environment variables from `env.example` in Netlify.

Email delivery is durable:

- `access-request` inserts request rows and creates `email_queue` jobs.
- It immediately attempts to process the queue.
- `process-email-queue` also runs on a Netlify schedule every 10 minutes to retry pending messages.
- Failed messages stay in Supabase with `attempts`, `last_error`, and `next_attempt_at` for inspection.
