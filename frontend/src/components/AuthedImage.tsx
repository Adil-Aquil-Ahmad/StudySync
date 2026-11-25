import { useEffect, useState } from "react";
import client from "../api/client";

interface Props {
  /** Path on the API, e.g. /question-papers/submissions/images/12 */
  path: string;
  alt: string;
  className?: string;
}

/**
 * Renders an image from an endpoint that requires authentication.
 *
 * A plain <img src> cannot send the Authorization header, so protected images come
 * back 401 and render as a broken icon. This fetches the bytes through the API client
 * and hands the element a blob URL instead.
 */
export default function AuthedImage({ path, alt, className }: Props) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let revoked = false;
    let objectUrl: string | null = null;

    (async () => {
      try {
        const { data } = await client.get<Blob>(path, { responseType: "blob" });
        if (revoked) return;
        objectUrl = URL.createObjectURL(data);
        setUrl(objectUrl);
      } catch {
        if (!revoked) setFailed(true);
      }
    })();

    return () => {
      revoked = true;
      // Blob URLs leak until revoked, and a long review session opens many.
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [path]);

  if (failed) {
    return (
      <div className={`flex items-center justify-center bg-slate-100 text-[10px] text-slate-400 ${className ?? ""}`}>
        unavailable
      </div>
    );
  }
  if (!url) {
    return <div className={`animate-pulse bg-slate-100 ${className ?? ""}`} />;
  }
  return <img src={url} alt={alt} className={className} />;
}
