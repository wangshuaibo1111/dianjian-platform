import { useEffect, useState } from "react";
import { API_URL } from "./api.js";

export default function AttachmentImage({ attachment, alt = "用户上传图片" }) {
  const [src, setSrc] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let objectUrl = "";
    let cancelled = false;
    setSrc("");
    setFailed(false);
    fetch(`${API_URL}/api/attachments/${encodeURIComponent(attachment.id)}`, {
      credentials: "include",
    })
      .then((response) => {
        if (!response.ok) throw new Error("图片加载失败");
        return response.blob();
      })
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [attachment.id]);

  if (failed) return <span className="muted">图片加载失败</span>;
  if (!src) return <span className="muted">图片加载中...</span>;
  return <img src={src} alt={alt} />;
}
