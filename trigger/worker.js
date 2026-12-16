// Starts the "feed" GitHub workflow. Secret GH_TOKEN: fine-grained token,
// repo aeonhem/au-breach-feed only, permission Actions: read and write.
const DISPATCH_URL =
  "https://api.github.com/repos/aeonhem/au-breach-feed/actions/workflows/feed.yml/dispatches";

export default {
  async scheduled(event, env, ctx) {
    const token = (env.GH_TOKEN || "").trim();
    // Log the token's shape only, never the token.
    if (!/^(github_pat_|ghp_)[A-Za-z0-9_]{20,}$/.test(token)) {
      throw new Error(`GH_TOKEN looks wrong (length ${token.length}). Set it again.`);
    }
    const res = await fetch(DISPATCH_URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "Content-Type": "application/json",
        "User-Agent": "au-breach-feed-trigger",
        "X-GitHub-Api-Version": "2022-11-28",
      },
      body: JSON.stringify({ ref: "main" }),
    });
    // 204 = started. Anything else is logged and fails the cron event.
    if (res.status !== 204) {
      const headers = JSON.stringify(Object.fromEntries(res.headers));
      throw new Error(`dispatch failed: ${res.status} ${res.statusText} ${headers} ${await res.text()}`);
    }
    console.log("feed dispatched");
  },
};
