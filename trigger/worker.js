// Starts the "feed" GitHub workflow. Secret GH_TOKEN: fine-grained token,
// repo aeonhem/au-breach-feed only, permission Actions: read and write.
const URL = "https://api.github.com/repos/aeonhem/au-breach-feed/actions/workflows/feed.yml/dispatches";

export default {
  async scheduled(event, env, ctx) {
    if (!env.GH_TOKEN) {
      console.log("GH_TOKEN secret missing - nothing sent");
      return;
    }
    const t = env.GH_TOKEN;
    console.log(`token shape: len=${t.length} pat=${t.trim().startsWith("github_pat_")} badchars=${/[^A-Za-z0-9_]/.test(t.trim())} edgespace=${t !== t.trim()}`);
    const res = await fetch(URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GH_TOKEN.trim()}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "au-breach-feed-trigger",
        "X-GitHub-Api-Version": "2022-11-28",
      },
      body: JSON.stringify({ ref: "main" }),
    });
    // 204 = started. Anything else is logged and fails the cron event.
    if (res.status !== 204) {
      const hdr = ["content-type", "x-github-request-id", "server"].map((h) => `${h}=${res.headers.get(h)}`).join(" ");
      throw new Error(`dispatch failed: ${res.status} ${hdr} ${await res.text()}`);
    }
    console.log("feed dispatched");
  },
};
