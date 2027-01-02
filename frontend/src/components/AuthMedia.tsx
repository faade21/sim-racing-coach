import React, { forwardRef, useEffect, useState } from 'react'
import { getAuthToken, resolveAuthorizedMediaUrl } from '../api'

export function useAuthMediaUrl(url: string | null | undefined): string | undefined {
  const token = getAuthToken()
  const needsAuthFetch = Boolean(url && token && url.startsWith('/api/'))
  const [resolved, setResolved] = useState<string | undefined>(() =>
    !url ? undefined : needsAuthFetch ? undefined : url
  )

  useEffect(() => {
    if (!url) {
      setResolved(undefined)
      return
    }
    if (!needsAuthFetch) {
      setResolved(url)
      return
    }
    let cancelled = false
    resolveAuthorizedMediaUrl(url).then((nextUrl) => {
      if (!cancelled) {
        setResolved(nextUrl || undefined)
      }
    })
    return () => {
      cancelled = true
    }
  }, [url, needsAuthFetch, token])

  return resolved
}

export const AuthAudio = forwardRef<
  HTMLAudioElement,
  Omit<React.AudioHTMLAttributes<HTMLAudioElement>, 'src'> & { src?: string | null }
>(function AuthAudio({ src, ...rest }, ref) {
  const resolvedSrc = useAuthMediaUrl(src)
  return <audio ref={ref} src={resolvedSrc} {...rest} />
})

export function AuthImg({
  src,
  ...rest
}: Omit<React.ImgHTMLAttributes<HTMLImageElement>, 'src'> & { src?: string | null }) {
  const resolvedSrc = useAuthMediaUrl(src)
  if (!resolvedSrc) return null
  return <img src={resolvedSrc} {...rest} />
}
