// Starts GitHub workflows on a schedule. Secret GH_TOKEN: fine-grained token for
// aeonhem/au-breach-feed and aeonhem/au-breach-tracker only, permission Actions: read and write.
const JOBS = {
  "*/15 * * * *": "aeonhem/au-breach-feed/actions/workflows/feed.yml",
  "17 */12 * * *": "aeonhem/au-breach-tracker/actions/workflows/collect.yml",
};

export default {
  async scheduled(event, env, ctx) {
    const path = JOBS[event.cron];
    if (!path) {
      throw new Error(`no job for cron "${event.cron}"`);
    }
    const token = (env.GH_TOKEN || "").trim();
    // Log the token's shape only, never the token.
    if (!/^(github_pat_|ghp_)[A-Za-z0-9_]{20,}$/.test(token)) {
      throw new Error(`GH_TOKEN looks wrong (length ${token.length}). Set it again.`);
    }
    const res = await fetch(`https://api.github.com/repos/${path}/dispatches`, {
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
      throw new Error(`${path}: dispatch failed: ${res.status} ${res.statusText} ${headers} ${await res.text()}`);
    }
    console.log(`dispatched ${path}`);
  },
};
