import { formatTime, t } from "./i18n.js";
import { authorName, cleanText, loginName, posts } from "./posts.js";

export const el = Object.fromEntries(
  Array.from(document.querySelectorAll("[id]"), (element) => [element.id, element]),
);
export const tabs = [...document.querySelectorAll(".tab")];

function node(tag, className = "", text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function button(label, onClick, className) {
  const control = node("button", className, label);
  control.type = "button";
  control.addEventListener("click", onClick);
  return control;
}

function avatar(author, name) {
  const badge = node("span", "avatar");
  const uin = encodeURIComponent(author?.uin || "");
  const url = String(author?.avatar ?? "").trim().replace(/^(?:http:)?\/\//i, "https://");
  const urls = [...new Set([
    /^https:\/\//i.test(url) ? url : "",
    uin && `https://q.qlogo.cn/headimg_dl?dst_uin=${uin}&spec=100`,
    uin && `https://q1.qlogo.cn/g?b=qq&nk=${uin}&s=100`,
  ].filter(Boolean))];
  const initial = Array.from(name.trim())[0]?.toUpperCase() || "Q";
  if (!urls.length) {
    badge.textContent = initial;
    return badge;
  }
  const image = node("img");
  image.alt = "";
  image.loading = "lazy";
  image.decoding = "async";
  image.addEventListener("error", () => {
    urls.shift();
    if (urls.length) image.src = urls[0];
    else badge.textContent = initial;
  });
  image.src = urls[0];
  badge.append(image);
  return badge;
}

export function renderAccount() {
  const login = posts.login;
  const name = login ? loginName() : t("accountLoading");
  el.accountName.textContent = name;
  el.accountMeta.textContent = login?.uin ? `QQ ${login.uin}`
    : t(login ? "bindCookie" : "accountPending");
  el.accountBox.querySelector(".avatar").replaceWith(avatar(login, login ? name : "Q"));
}

export function renderComposer(state) {
  el.publishButton.textContent = t(state.publishing ? "publishing" : "publish");
  el.publishButton.disabled = state.publishing || state.uploading;
  el.mediaInput.disabled = state.publishing || state.uploading;
  el.mediaStrip.replaceChildren(...state.media.map((item, index) => {
    const chip = node("div", "media-chip");
    const name = node("span", "", item.name || t("imageNumber", { number: index + 1 }));
    const remove = button(t("remove"), () => {
      state.media.splice(index, 1);
      renderComposer(state);
    });
    remove.disabled = state.publishing;
    chip.append(name, remove);
    return chip;
  }));
}

function postAuthor(post, className) {
  const name = authorName(post.author);
  const meta = node("span", className);
  meta.append(node("strong", "", name), node("span", "", formatTime(post.created_at)));
  return [avatar(post.author, name), meta];
}

function postMedia(url, video, preview = false) {
  const media = node(video ? "video" : "img");
  media.src = url;
  if (video) {
    media.playsInline = true;
    media.controls = preview;
    media.autoplay = preview;
    if (!preview) {
      media.muted = true;
      media.loop = true;
      media.className = "preview-video";
      media.addEventListener("mouseenter", () => media.play().catch(() => {}));
      media.addEventListener("mouseleave", () => {
        media.pause();
        media.currentTime = 0;
      });
    }
  } else {
    media.alt = t("imageAlt");
    media.loading = preview ? "eager" : "lazy";
  }
  return media;
}

function renderPost(post, state, actions) {
  const card = node("article", "post");
  const head = button("", () => actions.openDetail(post.id), "post-header");
  head.append(...postAuthor(post, "post-meta"));
  card.classList.toggle("selected", post.id === posts.selected?.id);
  card.append(head);
  const content = cleanText(post.content);
  if (content) card.append(node("p", "post-content", content));

  if (post.images?.length) {
    const count = Math.min(post.images.length, 9);
    const grid = node("div", `post-media media-grid media-layout-${count}`);
    for (const url of post.images) {
      const video = /\.(mp4|webm|ogg)(?:[?#]|$)/i.test(url);
      const media = postMedia(url, video);
      const open = button("", () => {
        el.previewMedia.replaceChildren(postMedia(url, video, true));
        el.lightbox.showModal();
      }, "media-button");
      open.setAttribute("aria-label", t("mediaPreview"));
      open.append(media);
      grid.append(open);
    }
    card.append(grid);
  }

  const controls = node("div", "post-actions");
  const like = button(`${post.liked ? "♥" : "♡"} ${post.stats?.likes ?? 0}`,
    () => actions.toggleLike(post), post.liked ? "liked" : "");
  like.disabled = state.pendingLikes.has(post.id);
  like.setAttribute("aria-label", t(post.liked ? "unlike" : "like"));
  const comment = button(`💬 ${post.stats?.comments ?? 0}`, () => actions.openDetail(post.id, true));
  comment.setAttribute("aria-label", t("comments"));
  controls.append(like, comment, button(t("viewDetails"), () => actions.openDetail(post.id)));
  card.append(controls);
  return card;
}

export function renderFeed(state, actions) {
  for (const tab of tabs) {
    const active = tab.dataset.scope === state.scope;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-pressed", String(active));
  }
  el.feedTitle.textContent = state.scope === "profile" && state.targetUin
    ? t("profileTitle", { uin: state.targetUin })
    : t(state.scope);
  el.feedMeta.textContent = state.loading || !state.feedRequest
    ? t(state.loading ? "loading" : "feedPending")
    : t("postCount", { count: posts.items.length });
  el.moreButton.hidden = !state.hasMore;
  el.moreButton.disabled = state.loading || state.appending;
  el.moreButton.textContent = t(state.appending ? "loading" : "loadMore");
  el.feed.replaceChildren(...posts.items.map((post) => renderPost(post, state, actions)));
  if (!posts.items.length && !state.loading && state.feedRequest) {
    el.feed.append(node("div", "empty-feed", t("noPosts")));
  }
}

function commentForm(state, actions, post, comment) {
  const form = node("form", comment ? "reply-form" : "comment-form");
  const input = node("textarea");
  const draftKey = JSON.stringify([post.id, comment?.id ?? null]);
  input.rows = comment ? 2 : 3;
  input.placeholder = comment ? t("replyTo", { author: authorName(comment.author) }) : t("commentPlaceholder");
  input.setAttribute("aria-label", input.placeholder);
  input.value = state.drafts.get(draftKey) ?? "";
  input.addEventListener("input", () => state.drafts.set(draftKey, input.value));
  const submit = node("button", "primary", t(comment ? "sendReply" : "send"));
  submit.type = "submit";
  submit.disabled = state.pendingComments.has(draftKey);
  const controls = node("div", "reply-form-actions");
  if (comment) {
    controls.append(button(t("cancel"), () => {
      state.drafts.delete(draftKey);
      actions.setReplyTarget(null);
    }, "ghost"));
  }
  controls.append(submit);
  form.append(input, controls);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    actions.sendComment(post, input.value, draftKey, comment);
  });
  return form;
}

function renderComment(post, comment, state, actions, children = []) {
  const row = node("div", "comment");
  const body = node("div", "comment-body");
  const author = authorName(comment.author);
  const content = cleanText(comment.content);
  body.append(node("strong", "", author), node("p", "", comment.replyTo
    ? t("replyContent", { author: authorName(comment.replyTo, "comment"), content })
    : content));
  row.append(avatar(comment.author, author), body);
  if (comment.can_reply) {
    row.append(button(t("reply"), () => actions.setReplyTarget(comment.id), "reply-btn"));
  }
  if (state.replyTarget !== null && state.replyTarget === comment.id) {
    row.append(commentForm(state, actions, post, comment));
  }
  if (children.length) {
    const group = node("div", "comment-children");
    group.append(...children.map((child) => renderComment(post, child, state, actions)));
    body.append(group);
  }
  return row;
}

export function renderDetail(state, actions) {
  const post = posts.selected;
  const loading = Boolean(post && post.id === state.detailLoadingId);
  el.detailEmpty.hidden = Boolean(post);
  el.detailContent.hidden = !post;
  el.detailContent.setAttribute("aria-busy", String(loading));
  if (!post) {
    el.detailContent.replaceChildren();
    return;
  }

  const active = document.activeElement;
  const focusSelector = active?.matches(".reply-form textarea") ? ".reply-form textarea"
    : active?.matches(".comment-form textarea") ? ".comment-form textarea" : null;
  const selection = focusSelector && [active.selectionStart, active.selectionEnd];
  const header = node("div", "detail-header");
  header.append(...postAuthor(post, "detail-meta"));
  const controls = node("div", "detail-actions");
  const like = button(t(post.liked ? "unlike" : "like"), () => actions.toggleLike(post));
  like.disabled = state.pendingLikes.has(post.id);
  controls.append(like);
  if (post.can_delete) controls.append(button(t("delete"), () => actions.deletePost(post), "danger"));
  header.append(controls);

  const comments = node("div", "comments");
  comments.append(node("h2", "", t("comments")));
  if (loading) comments.append(node("div", "detail-loading", t("detailLoading")));
  const items = post.comments ?? [];
  const roots = new Set(items.filter((item) => !item.parent_id).map((item) => String(item.id)));
  // QQ Space replies have one nesting level. Show orphaned replies at the top level.
  const children = new Map();
  for (const item of items) {
    const parent = String(item.parent_id);
    if (!roots.has(parent)) continue;
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(item);
  }
  for (const item of items) {
    if (roots.has(String(item.parent_id))) continue;
    comments.append(renderComment(post, item, state, actions, children.get(String(item.id))));
  }
  if (!items.length && !loading) comments.append(node("p", "muted", t("noComments")));
  const content = cleanText(post.content);
  el.detailContent.replaceChildren(header, ...(content ? [node("p", "post-content", content)] : []),
    comments, commentForm(state, actions, post));
  if (focusSelector) {
    const input = el.detailContent.querySelector(focusSelector);
    input?.focus({ preventScroll: true });
    input?.setSelectionRange(...selection);
  }
}
