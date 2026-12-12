import { useEffect } from "react";

/**
 * 轻量 Toast：固定在页面顶部居中，自动消失，不占布局。
 * message 为空时不渲染；onClose 由父组件清空 message。
 */
export default function Toast({
  message,
  type = "success",
  duration = 2800,
  onClose,
}) {
  useEffect(() => {
    if (!message) return undefined;
    const timer = setTimeout(onClose, duration);
    return () => clearTimeout(timer);
  }, [message, duration, onClose]);

  if (!message) return null;

  return (
    <div className={`toast toast-${type}`} role="status" aria-live="polite">
      {message}
    </div>
  );
}
