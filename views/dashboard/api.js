export const bridge = window.AstrBotPluginView ?? window.AstrBotPluginPage;

export async function withTimeout(promise, timeoutMs, message) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(message)), timeoutMs);
  });
  try {
    return await Promise.race([promise, timeout]);
  } finally {
    clearTimeout(timer);
  }
}

export async function request(promise, { timeout, failure }) {
  const result = await withTimeout(promise, 20000, timeout);
  if (result?.status === "error" || result?.ok === false) {
    const detail = result.error;
    throw new Error(result.message || detail?.message || detail || failure);
  }
  return result?.ok === true ? result.data ?? {} : result ?? {};
}
