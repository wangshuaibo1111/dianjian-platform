import { useEffect } from "react";
import { createPortal } from "react-dom";

export default function ImageLightbox({ src, onClose }) {
  useEffect(() => {
    if (!src) return undefined;
    const onKey = (event) => { if (event.key === "Escape") onClose?.(); };
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previous;
      window.removeEventListener("keydown", onKey);
    };
  }, [src, onClose]);

  if (!src) return null;
  return createPortal(
    <div className="image-lightbox" role="dialog" aria-modal="true" onClick={onClose}>
      <button className="image-lightbox-close" onClick={onClose} aria-label="关闭图片">×</button>
      <img src={src} alt="图片大图" onClick={(event) => event.stopPropagation()} />
    </div>,
    document.body,
  );
}
