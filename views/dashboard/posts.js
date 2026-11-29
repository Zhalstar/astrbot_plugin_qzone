import { bridge } from "./api.js";
import { t } from "./i18n.js";

export const posts = {
  items: [],
  selected: null,
  login: null,
  authors: new Map(),
  versions: new Map(),
};

export function cleanText(value) {
  return String(value ?? "")
    .replace(/\r\n/g, "\n")
    .replace(/[ \t]+\n/g, "\n")
    .replace(/\n[ \t]+/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function authorKey(uin) {
  const value = Number(uin);
  return Number.isFinite(value) && value > 0 ? String(Math.trunc(value)) : "";
}

function nickname(author) {
  const name = String(author?.nickname ?? "").trim();
  const legacy = bridge.getI18n()["zh-CN"]?.views?.dashboard?.legacyNicknames ?? [];
  return name === authorKey(author?.uin) || legacy.includes(name) || /^(?:QQ\s*)?\d{5,}$/i.test(name)
    ? ""
    : name;
}

export function rememberAuthors(author, comments) {
  for (const item of [author, ...(comments ?? []).map((comment) => comment.author)]) {
    const key = authorKey(item?.uin);
    const name = nickname(item);
    if (key && name) posts.authors.set(key, name);
  }
}

export function loginName() {
  const { login } = posts;
  return nickname(login) || posts.authors.get(authorKey(login?.uin))
    || t(login?.bound || login?.uin ? "me" : "unbound");
}

export function authorName(author, fallback = "authorFallback") {
  const key = authorKey(author?.uin);
  if (key && key === authorKey(posts.login?.uin)) return loginName();
  return nickname(author) || posts.authors.get(key) || t(fallback);
}

export function mergeAuthor(base, patch) {
  return {
    ...base,
    ...patch,
    nickname: nickname(patch) ? patch.nickname : base?.nickname || patch?.nickname,
    avatar: patch?.avatar || base?.avatar,
  };
}

function mergePost(base, patch) {
  return {
    ...base,
    ...patch,
    author: mergeAuthor(base.author, patch.author),
    stats: { ...base.stats, ...patch.stats },
  };
}

export function findPost(id) {
  if (posts.selected?.id === id) return posts.selected;
  return posts.items.find((item) => item.id === id);
}

export function updatePost(id, patch, local = false) {
  posts.items = posts.items.map((item) => item.id === id ? mergePost(item, patch) : item);
  if (posts.selected?.id === id) posts.selected = mergePost(posts.selected, patch);
  if (local) posts.versions.set(id, (posts.versions.get(id) ?? 0) + 1);
  return findPost(id);
}

function commentKey(comment) {
  const id = String(comment.id || comment.commentid || "").trim();
  if (id) return `id:${id}`;
  return JSON.stringify([authorKey(comment.author?.uin), cleanText(comment.content), comment.created_at]);
}

export function mergeDetail(remote, versionAtRequest) {
  const current = findPost(remote.id);
  if (!current || posts.versions.get(remote.id) === versionAtRequest) return remote;

  // A detail response can arrive after local likes or comments have changed.
  const localComments = new Map((current.comments ?? []).map((comment) => [commentKey(comment), comment]));
  const comments = (remote.comments ?? []).map((comment) => {
    const key = commentKey(comment);
    const local = localComments.get(key);
    localComments.delete(key);
    if (!local) return comment;
    return {
      ...local,
      ...comment,
      author: mergeAuthor(local.author, comment.author),
      content: cleanText(comment.content) ? comment.content : local.content,
    };
  });
  return mergePost(remote, {
    liked: current.liked,
    stats: current.stats,
    comments: [...comments, ...localComments.values()],
  });
}
