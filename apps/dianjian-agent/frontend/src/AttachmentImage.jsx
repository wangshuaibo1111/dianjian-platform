import { useState } from "react";
import { API_URL } from "./api.js";

export default function AttachmentImage({ attachment, alt = "用户上传图片", onClick }) {
  const [failed, setFailed] = useState(false);
  const src = `${API_URL}/api/attachments/${encodeURIComponent(attachment.id)}`;

  if (failed) return <span className="muted">图片加载失败</span>;
  return (
    <img
      src={src}
      alt={alt}
      loading="lazy"
      className="attachment-image"
      onClick={() => onClick?.(src)}
      onError={() => setFailed(true)}
      style={{ cursor: onClick ? "zoom-in" : undefined }}
    />
  );
}
