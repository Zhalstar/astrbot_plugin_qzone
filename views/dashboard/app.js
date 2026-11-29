import { bridge, request, withTimeout } from "./api.js";
import { applyStaticText, t } from "./i18n.js";
import { findPost, mergeAuthor, mergeDetail, posts, rememberAuthors, updatePost } from "./posts.js";
import { el, renderAccount, renderComposer, renderDetail, renderFeed, tabs } from "./view.js";

const state = {
  scope: "friends",
  targetUin: "",
  cursor: "",
  hasMore: false,
  loading: false,
  appending: false,
  feedRequest: 0,
  detailRequest: 0,
  detailLoadingId: null,
  replyTarget: null,
  drafts: new Map(),
  pendingComments: new Set(),
  pendingLikes: new Set(),
  media: [],
  imageLimit: 9,
  uploading: false,
  publishing: false,
  notice: null,
};

const actions = { openDetail, toggleLike, sendComment, setReplyTarget, deletePost };

function notice(key, tone = "info", values, message) {
  state.notice = key || message ? { key, tone, values, message } : null;
  el.notice.hidden = !state.notice;
  el.notice.dataset.tone = tone;
  el.notice.textContent = message || (key ? t(key, values) : "");
}

const get = (route, params) => request(bridge.apiGet(`page/${route}`, params), {
  timeout: t("requestTimeout"), failure: t("requestFailed"),
});
const post = (route, body) => request(bridge.apiPost(`page/${route}`, body), {
  timeout: t("requestTimeout"), failure: t("requestFailed"),
});

function refreshPostViews(id) {
  renderFeed(state, actions);
  if (posts.selected?.id === id) renderDetail(state, actions);
}

async function loadFeed({ append = false } = {}) {
  const requestId = ++state.feedRequest;
  if (!append) {
    posts.items = [];
    state.cursor = "";
    state.hasMore = false;
  }
  const needsTarget = state.scope === "profile" && !state.targetUin;
  state.loading = !append && !needsTarget;
  state.appending = append;
  renderFeed(state, actions);
  if (needsTarget) {
    notice("targetRequired", "warn");
    return;
  }

  const params = { scope: state.scope, limit: 10 };
  if (append && state.cursor) params.cursor = state.cursor;
  if (state.scope === "profile") params.hostuin = state.targetUin;
  try {
    const data = await get("feed", params);
    if (requestId !== state.feedRequest) return;
    state.cursor = data.cursor || "";
    state.hasMore = Boolean(data.has_more);
    const items = data.items ?? [];
    for (const item of items) rememberAuthors(item.author, item.comments);
    posts.items = append ? [...posts.items, ...items] : items;
    renderAccount();
    notice(null);
  } catch (error) {
    if (requestId === state.feedRequest) notice("feedFailed", "error", null, error.message);
  } finally {
    if (requestId === state.feedRequest) {
      state.loading = state.appending = false;
      renderFeed(state, actions);
    }
  }
}

async function openDetail(id, focusComment = false) {
  const requestId = ++state.detailRequest;
  const version = posts.versions.get(id);
  if (posts.selected?.id !== id) state.replyTarget = null;
  posts.selected = findPost(id) ?? null;
  state.detailLoadingId = id;
  renderDetail(state, actions);
  renderFeed(state, actions);
  if (focusComment) el.detailContent.querySelector(".comment-form textarea")?.focus();
  try {
    const data = await get("detail", { id });
    if (requestId !== state.detailRequest) return;
    const incoming = mergeDetail(data.post, version);
    rememberAuthors(incoming.author, incoming.comments);
    posts.selected = updatePost(id, incoming) ?? incoming;
  } catch (error) {
    if (requestId === state.detailRequest) notice("detailFailed", "error", null, error.message);
  } finally {
    if (requestId === state.detailRequest) {
      state.detailLoadingId = null;
      refreshPostViews(id);
    }
  }
}

async function toggleLike(item) {
  const { id } = item;
  if (state.pendingLikes.has(id)) return;
  const current = findPost(id) ?? item;
  if (current.liked) {
    notice("unlikeUnavailable", "warn");
    return;
  }
  state.pendingLikes.add(id);
  const likes = Number(current.stats?.likes || 0);
  updatePost(id, { liked: true, stats: { likes: likes + 1 } }, true);
  refreshPostViews(id);
  try {
    const data = await post("like", { id, unlike: false });
    const liked = Boolean(data.liked);
    updatePost(id, { liked, stats: { likes: likes + Number(liked) } }, true);
    const pending = data.verified === false || data.operation_status === "accepted_pending_verification";
    notice(pending ? "likeSyncing" : null, pending ? "warn" : "info");
  } catch (error) {
    updatePost(id, { liked: false, stats: { likes } }, true);
    notice("likeFailed", "error", null, error.message);
  } finally {
    state.pendingLikes.delete(id);
    refreshPostViews(id);
  }
}

function setReplyTarget(id) {
  state.replyTarget = state.replyTarget === id ? null : id;
  renderDetail(state, actions);
  if (state.replyTarget !== null) el.detailContent.querySelector(".reply-form textarea")?.focus();
}

async function sendComment(item, value, draftKey, parent) {
  const content = value.trim();
  if (!content || state.pendingComments.has(draftKey)) return;
  const { id } = item;
  const current = findPost(id) ?? item;
  const temporary = {
    id: `pending_${Date.now()}_${Math.random().toString(36).slice(2)}`,
    author: posts.login ?? {},
    content,
    created_at: Math.floor(Date.now() / 1000),
    can_reply: false,
  };
  if (parent) {
    // Replies to nested comments belong to the same top-level comment.
    temporary.parent_id = parent.parent_id || parent.id;
    temporary.replyTo = parent.author ?? {};
    state.replyTarget = null;
  }
  state.pendingComments.add(draftKey);
  updatePost(id, {
    comments: [...(current.comments ?? []), temporary],
    stats: { comments: Number(current.stats?.comments || 0) + 1 },
  }, true);
  refreshPostViews(id);
  try {
    const data = parent
      ? await post("reply", { id, commentid: parent.id, comment_uin: parent.author?.uin, content })
      : await post("comment", { id, content });
    const saved = (parent ? data.reply : data.comment) ?? {};
    const author = mergeAuthor(temporary.author, saved.author);
    rememberAuthors(author);
    const comments = findPost(id)?.comments ?? [];
    updatePost(id, { comments: comments.map((comment) => comment.id === temporary.id ? {
      ...comment,
      id: saved.id || temporary.id,
      author,
      content: saved.content || content,
      can_reply: !parent && Boolean(saved.id),
    } : comment) }, true);
    if (state.drafts.get(draftKey)?.trim() === content) state.drafts.delete(draftKey);
    notice(parent ? "replySent" : "commentSent", "success");
  } catch (error) {
    const latest = findPost(id);
    const comments = latest?.comments ?? [];
    if (comments.some((comment) => comment.id === temporary.id)) {
      updatePost(id, {
        comments: comments.filter((comment) => comment.id !== temporary.id),
        stats: { comments: Math.max(0, Number(latest.stats?.comments || 0) - 1) },
      }, true);
    }
    if (parent && posts.selected?.id === id && state.replyTarget === null) state.replyTarget = parent.id;
    notice(parent ? "replyFailed" : "commentFailed", "error", null, error.message);
  } finally {
    state.pendingComments.delete(draftKey);
    refreshPostViews(id);
  }
}

async function deletePost(item) {
  const dialog = el.deleteDialog;
  if (dialog.open) return;
  dialog.returnValue = "cancel";
  dialog.showModal();
  await new Promise((resolve) => dialog.addEventListener("close", resolve, { once: true }));
  if (dialog.returnValue !== "delete") return;
  try {
    await post("delete", { id: item.id });
    posts.items = posts.items.filter((entry) => entry.id !== item.id);
    if (posts.selected?.id === item.id) {
      posts.selected = null;
      state.detailRequest++;
      state.detailLoadingId = null;
      state.replyTarget = null;
      renderDetail(state, actions);
    }
    notice("deleted", "success");
    renderFeed(state, actions);
  } catch (error) {
    notice("deleteFailed", "error", null, error.message);
  }
}

async function publish(event) {
  event.preventDefault();
  if (state.publishing || state.uploading) return;
  const content = el.publishContent.value;
  if (!content.trim() && !state.media.length) {
    notice("publishEmpty", "warn");
    return;
  }
  state.publishing = true;
  renderComposer(state);
  try {
    const data = await post("publish", { content, media: state.media });
    if (el.publishContent.value === content) el.publishContent.value = "";
    state.media = [];
    if (data.post) {
      data.post.author = mergeAuthor(posts.login, data.post.author);
      rememberAuthors(data.post.author, data.post.comments);
      posts.items = [data.post, ...posts.items];
      renderFeed(state, actions);
    } else {
      await loadFeed();
    }
    notice("published", "success");
  } catch (error) {
    notice("publishFailed", "error", null, error.message);
  } finally {
    state.publishing = false;
    renderComposer(state);
  }
}

async function uploadFiles() {
  state.uploading = true;
  renderComposer(state);
  try {
    for (const file of el.mediaInput.files) {
      if (state.media.length >= state.imageLimit) {
        notice("imageLimit", "warn", { count: state.imageLimit });
        break;
      }
      try {
        const data = await request(bridge.upload("page/upload-media", file), {
          timeout: t("uploadTimeout"), failure: t("uploadFailed"),
        });
        if (!data.media) throw new Error(t("uploadFailed"));
        state.media.push(data.media);
      } catch (error) {
        notice("uploadFailed", "error", null, error.message);
      }
    }
  } finally {
    el.mediaInput.value = "";
    state.uploading = false;
    renderComposer(state);
  }
}

async function init() {
  if (!bridge) {
    notice(null, "error", null, "Open QQ Space from the AstrBot dashboard.");
    return;
  }
  try {
    await withTimeout(bridge.ready(), 5000, "The AstrBot dashboard did not respond. Refresh this page to retry.");
  } catch (error) {
    notice(null, "error", null, error.message);
    return;
  }

  let locale;
  bridge.onContext((context) => {
    if (locale === context.locale) return;
    locale = context.locale || bridge.getLocale();
    applyStaticText(locale);
    renderAccount();
    renderComposer(state);
    renderFeed(state, actions);
    renderDetail(state, actions);
    if (state.notice) {
      const { key, tone, values, message } = state.notice;
      notice(key, tone, values, message);
    }
  });
  for (const tab of tabs) {
    tab.addEventListener("click", () => {
      state.scope = tab.dataset.scope;
      if (state.scope !== "profile") state.targetUin = el.targetUin.value = "";
      loadFeed();
    });
  }
  el.targetForm.addEventListener("submit", (event) => {
    event.preventDefault();
    state.scope = "profile";
    state.targetUin = el.targetUin.value.trim();
    loadFeed();
  });
  el.refreshButton.addEventListener("click", () => loadFeed());
  el.moreButton.addEventListener("click", () => loadFeed({ append: true }));
  el.publishForm.addEventListener("submit", publish);
  el.mediaInput.addEventListener("change", uploadFiles);
  el.lightbox.addEventListener("click", (event) => {
    if (event.target === el.lightbox) el.lightbox.close();
  });
  el.lightbox.addEventListener("close", () => el.previewMedia.replaceChildren());

  try {
    const status = await get("status");
    posts.login = status.login;
    state.imageLimit = status.limits?.images || 9;
    renderAccount();
    if (!state.feedRequest) await loadFeed();
  } catch (error) {
    notice("initFailed", "error", null, error.message);
  }
}

init();
