import { NextRequest, NextResponse } from 'next/server';

export interface LiveModelItem {
  id: string;
  name: string;
  contextWindow?: string;
  speed?: 'Ultra Fast' | 'Fast' | 'Balanced' | 'Deep Reasoning';
  badge?: string;
  description: string;
  isChat?: boolean;
  ownedBy?: string;
  created?: number;
}

export async function POST(request: NextRequest) {
  try {
    const body = await request.json();
    const { platform, apiKey, endpoint } = body;

    if (!platform) {
      return NextResponse.json({ ok: false, error: 'Platform identifier is required.' }, { status: 400 });
    }

    if (platform !== 'ollama' && (!apiKey || !apiKey.trim())) {
      return NextResponse.json(
        { ok: false, error: `Please enter an API key for ${platform} to fetch live models.` },
        { status: 400 }
      );
    }

    const cleanKey = apiKey ? apiKey.trim() : '';

    let models: LiveModelItem[] = [];

    switch (platform.toLowerCase()) {
      case 'openai': {
        const res = await fetch('https://api.openai.com/v1/models', {
          method: 'GET',
          headers: {
            Authorization: `Bearer ${cleanKey}`,
          },
          signal: AbortSignal.timeout(12000),
        });

        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          const errMsg = errData.error?.message || `OpenAI API returned HTTP ${res.status}: ${res.statusText}`;
          return NextResponse.json({ ok: false, error: errMsg }, { status: res.status });
        }

        const data = await res.json();
        const rawList: Array<{ id: string; created?: number; owned_by?: string }> = data.data || [];

        // Distinguish chat/reasoning vs specialized non-chat (whisper, tts, dall-e, embeddings)
        const nonChatPrefixes = ['text-embedding', 'dall-e', 'whisper', 'tts', 'babbage', 'davinci'];

        models = rawList.map((item) => {
          const id = item.id;
          const isNonChat = nonChatPrefixes.some((prefix) => id.startsWith(prefix));
          const isChat = !isNonChat && (id.includes('gpt') || id.includes('o1') || id.includes('o3') || id.includes('chat'));

          let contextWindow = '128k tokens';
          let speed: 'Ultra Fast' | 'Fast' | 'Balanced' | 'Deep Reasoning' = 'Balanced';
          let badge: string | undefined;
          let description = `OpenAI model ${id}.`;

          if (id.startsWith('o3')) {
            contextWindow = '200k tokens';
            speed = 'Deep Reasoning';
            badge = 'STEM & Logic Champion';
            description = 'High-performance frontier reasoning model for rigorous mathematical and coding synthesis.';
          } else if (id.startsWith('o1')) {
            contextWindow = '200k tokens';
            speed = 'Deep Reasoning';
            badge = 'Deep Reasoning';
            description = 'Slow-thinking reasoning model with extensive chain-of-thought verification.';
          } else if (id.includes('gpt-4o-mini')) {
            contextWindow = '128k tokens';
            speed = 'Ultra Fast';
            badge = 'Cost & Speed Optimized';
            description = 'Low-latency multimodal model optimized for iterative queries and screening.';
          } else if (id.includes('gpt-4o')) {
            contextWindow = '128k tokens';
            speed = 'Fast';
            badge = 'Multimodal Flagship';
            description = 'Versatile high-intelligence flagship model with strong general data analysis.';
          } else if (id.includes('gpt-4.5')) {
            contextWindow = '128k tokens';
            speed = 'Balanced';
            badge = 'Latest Frontier';
            description = 'Frontier model with deep intuition and nuanced instruction following.';
          } else if (id.includes('gpt-4-turbo') || id.includes('gpt-4')) {
            contextWindow = '128k tokens';
            speed = 'Balanced';
            description = 'Standard GPT-4 model with reliable complex task execution.';
          }

          return {
            id,
            name: id,
            contextWindow,
            speed,
            badge,
            description,
            isChat,
            ownedBy: item.owned_by,
            created: item.created,
          };
        });

        // Sort so reasoning and modern chat models come first, then older models
        models.sort((a, b) => {
          const priority = (m: LiveModelItem) => {
            if (m.id.startsWith('o3')) return 10;
            if (m.id.startsWith('o1')) return 9;
            if (m.id.startsWith('gpt-4.5')) return 8;
            if (m.id.startsWith('gpt-4o')) return 7;
            if (m.id.includes('gpt-4')) return 6;
            if (m.isChat) return 5;
            return 1;
          };
          const pA = priority(a);
          const pB = priority(b);
          if (pA !== pB) return pB - pA;
          return (b.created || 0) - (a.created || 0);
        });

        break;
      }

      case 'anthropic': {
        const res = await fetch('https://api.anthropic.com/v1/models?limit=50', {
          method: 'GET',
          headers: {
            'x-api-key': cleanKey,
            'anthropic-version': '2023-06-01',
          },
          signal: AbortSignal.timeout(12000),
        });

        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          const errMsg =
            errData.error?.message || `Anthropic API returned HTTP ${res.status}: ${res.statusText}`;
          return NextResponse.json({ ok: false, error: errMsg }, { status: res.status });
        }

        const data = await res.json();
        const rawList: Array<{ id: string; display_name?: string; created_at?: string }> = data.data || [];

        models = rawList.map((item) => {
          const id = item.id;
          const name = item.display_name || id;
          let speed: 'Ultra Fast' | 'Fast' | 'Balanced' | 'Deep Reasoning' = 'Balanced';
          let badge: string | undefined;
          let description = `Anthropic foundation model: ${name}.`;

          if (id.includes('3-7-sonnet')) {
            speed = 'Deep Reasoning';
            badge = 'Hybrid Reasoning Flagship';
            description = 'Hybrid reasoning and coding model. Excels at complex data science pipelines and hypothesis testing.';
          } else if (id.includes('3-5-sonnet')) {
            speed = 'Balanced';
            badge = 'Technical Flagship';
            description = 'High-performance frontier model for rigorous data analysis, schema validation, and SQL/Python generation.';
          } else if (id.includes('3-5-haiku')) {
            speed = 'Ultra Fast';
            badge = 'Sub-Second Latency';
            description = 'Rapid inductive screening and low-latency preprocessing before heavy sandbox model training.';
          } else if (id.includes('opus')) {
            speed = 'Deep Reasoning';
            badge = 'Deep Analysis';
            description = 'Comprehensive research model with deep theoretical comprehension.';
          }

          return {
            id,
            name,
            contextWindow: '200k tokens',
            speed,
            badge,
            description,
            isChat: true,
          };
        });

        // Ensure latest 3.7 and 3.5 Sonnet appear at top
        models.sort((a, b) => {
          const score = (m: LiveModelItem) => {
            if (m.id.includes('3-7-sonnet')) return 10;
            if (m.id.includes('3-5-sonnet')) return 9;
            if (m.id.includes('3-5-haiku')) return 8;
            if (m.id.includes('opus')) return 7;
            return 1;
          };
          return score(b) - score(a);
        });

        break;
      }

      case 'google': {
        const res = await fetch(`https://generativelanguage.googleapis.com/v1beta/models?key=${cleanKey}`, {
          method: 'GET',
          signal: AbortSignal.timeout(12000),
        });

        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          const errMsg =
            errData.error?.message || `Google Gemini API returned HTTP ${res.status}: ${res.statusText}`;
          return NextResponse.json({ ok: false, error: errMsg }, { status: res.status });
        }

        const data = await res.json();
        const rawList: Array<{
          name: string;
          displayName?: string;
          description?: string;
          inputTokenLimit?: number;
          supportedGenerationMethods?: string[];
        }> = data.models || [];

        // Filter to content generation models
        const contentModels = rawList.filter((m) =>
          m.supportedGenerationMethods ? m.supportedGenerationMethods.includes('generateContent') : true
        );

        models = contentModels.map((item) => {
          const cleanId = item.name.replace(/^models\//, '');
          const name = item.displayName || cleanId;
          const tokens = item.inputTokenLimit || 1000000;
          const contextWindow =
            tokens >= 1000000
              ? `${(tokens / 1000000).toFixed(0)}M tokens`
              : `${Math.round(tokens / 1000)}k tokens`;

          let speed: 'Ultra Fast' | 'Fast' | 'Balanced' | 'Deep Reasoning' = 'Balanced';
          let badge: string | undefined;

          if (cleanId.includes('flash')) {
            speed = 'Ultra Fast';
            badge = 'High Throughput';
          } else if (cleanId.includes('pro')) {
            speed = 'Deep Reasoning';
            badge = `${contextWindow} Context`;
          }

          if (cleanId.includes('2.5') || cleanId.includes('2.0')) {
            badge = badge ? `${badge} • Latest` : 'Next-Gen';
          }

          return {
            id: cleanId,
            name,
            contextWindow,
            speed,
            badge,
            description: item.description || `Google Gemini model with ${contextWindow} window.`,
            isChat: true,
          };
        });

        models.sort((a, b) => {
          const score = (m: LiveModelItem) => {
            if (m.id.includes('2.5-flash')) return 10;
            if (m.id.includes('2.0-flash')) return 9;
            if (m.id.includes('2.0-pro')) return 8;
            if (m.id.includes('1.5-pro')) return 7;
            if (m.id.includes('1.5-flash')) return 6;
            return 1;
          };
          return score(b) - score(a);
        });

        break;
      }

      case 'deepseek': {
        const res = await fetch('https://api.deepseek.com/models', {
          method: 'GET',
          headers: {
            Authorization: `Bearer ${cleanKey}`,
          },
          signal: AbortSignal.timeout(12000),
        });

        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          const errMsg =
            errData.error?.message || `DeepSeek API returned HTTP ${res.status}: ${res.statusText}`;
          return NextResponse.json({ ok: false, error: errMsg }, { status: res.status });
        }

        const data = await res.json();
        const rawList: Array<{ id: string; owned_by?: string }> = data.data || [];

        models = rawList.map((item) => {
          const id = item.id;
          const isReasoner = id.includes('reasoner') || id.includes('r1');

          return {
            id,
            name: isReasoner ? 'DeepSeek-R1 (Reasoner)' : id === 'deepseek-chat' ? 'DeepSeek-V3' : id,
            contextWindow: '64k tokens',
            speed: isReasoner ? 'Deep Reasoning' : 'Fast',
            badge: isReasoner ? 'Chain-of-Thought Flagship' : 'High Throughput',
            description: isReasoner
              ? 'Reinforced reasoning model with visible internal chain-of-thought.'
              : 'Versatile general reasoning and code synthesis model.',
            isChat: true,
          };
        });

        break;
      }

      case 'groq': {
        const res = await fetch('https://api.groq.com/openai/v1/models', {
          method: 'GET',
          headers: {
            Authorization: `Bearer ${cleanKey}`,
          },
          signal: AbortSignal.timeout(12000),
        });

        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          const errMsg =
            errData.error?.message || `Groq API returned HTTP ${res.status}: ${res.statusText}`;
          return NextResponse.json({ ok: false, error: errMsg }, { status: res.status });
        }

        const data = await res.json();
        const rawList: Array<{
          id: string;
          active?: boolean;
          context_window?: number;
          owned_by?: string;
        }> = data.data || [];

        const activeModels = rawList.filter((m) => m.active !== false);

        models = activeModels.map((item) => {
          const id = item.id;
          const context = item.context_window
            ? `${Math.round(item.context_window / 1000)}k tokens`
            : '128k tokens';

          let speed: 'Ultra Fast' | 'Fast' | 'Balanced' | 'Deep Reasoning' = 'Ultra Fast';
          let badge = '300+ tok/sec LPU';

          if (id.includes('r1') || id.includes('reasoner')) {
            speed = 'Fast';
            badge = 'Distilled Reasoning';
          } else if (id.includes('llama-3.3')) {
            badge = 'Flagship Versatile';
          }

          return {
            id,
            name: id,
            contextWindow: context,
            speed,
            badge,
            description: `Groq hardware-accelerated model ${id} running on LPUs.`,
            isChat: true,
            ownedBy: item.owned_by,
          };
        });

        models.sort((a, b) => {
          const score = (m: LiveModelItem) => {
            if (m.id.includes('llama-3.3-70b')) return 10;
            if (m.id.includes('r1-distill')) return 9;
            if (m.id.includes('llama-3.1-70b')) return 8;
            return 1;
          };
          return score(b) - score(a);
        });

        break;
      }

      case 'ollama': {
        const targetHost = endpoint || cleanKey || 'http://localhost:11434';
        const normalizedHost = targetHost.replace(/\/$/, '');

        let res: Response;
        try {
          res = await fetch(`${normalizedHost}/api/tags`, {
            method: 'GET',
            signal: AbortSignal.timeout(6000),
          });
        } catch (err: any) {
          return NextResponse.json(
            {
              ok: false,
              error: `Could not reach Ollama at ${normalizedHost}. Ensure Ollama is running ('ollama serve') and accessible. Details: ${err.message}`,
            },
            { status: 502 }
          );
        }

        if (!res.ok) {
          return NextResponse.json(
            {
              ok: false,
              error: `Ollama host returned HTTP ${res.status}: ${res.statusText}`,
            },
            { status: res.status }
          );
        }

        const data = await res.json();
        const rawList: Array<{
          name: string;
          model?: string;
          size?: number;
          details?: { family?: string; parameter_size?: string; quantization_level?: string };
        }> = data.models || [];

        if (rawList.length === 0) {
          return NextResponse.json({
            ok: true,
            models: [],
            count: 0,
            message: 'Ollama is reachable, but no local models were found. Run "ollama pull qwen2.5-coder" to install models.',
            fetchedAt: new Date().toISOString(),
          });
        }

        models = rawList.map((item) => {
          const id = item.name || item.model || 'unknown';
          const paramSize = item.details?.parameter_size || '';
          const quant = item.details?.quantization_level || '';
          const family = item.details?.family || '';

          const sizeGb = item.size ? `${(item.size / (1024 * 1024 * 1024)).toFixed(1)} GB` : '';

          return {
            id,
            name: id,
            contextWindow: 'Configurable Context',
            speed: 'Balanced',
            badge: paramSize ? `${paramSize} Local` : 'Air-Gapped',
            description: `Local on-premises model (${[family, paramSize, quant, sizeGb].filter(Boolean).join(' • ')}).`,
            isChat: true,
          };
        });

        break;
      }

      default:
        return NextResponse.json(
          { ok: false, error: `Platform "${platform}" is not currently supported for live model inspection.` },
          { status: 400 }
        );
    }

    return NextResponse.json({
      ok: true,
      platform,
      models,
      count: models.length,
      fetchedAt: new Date().toISOString(),
    });
  } catch (error: any) {
    return NextResponse.json(
      {
        ok: false,
        error: error?.message || 'An unexpected error occurred while fetching live models.',
      },
      { status: 500 }
    );
  }
}
