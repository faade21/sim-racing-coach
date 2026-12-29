import { useCallback, useEffect, useRef, useState } from 'react'

type WakeMode = 'off' | 'native' | 'video'

interface WakeLockSentinelLike {
  released: boolean
  release: () => Promise<void>
  addEventListener?: (type: string, listener: () => void) => void
}

const STORAGE_KEY = 'simcoach_wakelock_v1'

/**
 * Keeps the screen awake during driving sessions (tablets, laptops, Pitwall displays):
 * 1. Primary: Standard Screen Wake Lock API (`navigator.wakeLock.request('screen')`) on localhost/HTTPS.
 * 2. Fallback: Tiny invisible muted 1fps Canvas->Video loop (`playsInline muted loop`) so it ALSO
 *    prevents screen sleep on non-HTTPS LAN URLs like `http://192.168.1.50:8000`!
 * Automatically re-acquires on tab visibility return and first user interaction.
 */
export function useScreenWakeLock() {
  const [enabled, setEnabled] = useState<boolean>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY)
      return saved === null ? true : saved === '1'
    } catch {
      return true
    }
  })
  const [mode, setMode] = useState<WakeMode>('off')

  const sentinelRef = useRef<WakeLockSentinelLike | null>(null)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const canvasTimerRef = useRef<number | null>(null)
  const streamRef = useRef<MediaStream | null>(null)

  const releaseAll = useCallback(async () => {
    if (sentinelRef.current) {
      try {
        await sentinelRef.current.release()
      } catch {
        // ignore
      }
      sentinelRef.current = null
    }
    if (canvasTimerRef.current !== null) {
      window.clearInterval(canvasTimerRef.current)
      canvasTimerRef.current = null
    }
    if (videoRef.current) {
      try {
        videoRef.current.pause()
        videoRef.current.srcObject = null
        videoRef.current.remove()
      } catch {
        // ignore
      }
      videoRef.current = null
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop())
      streamRef.current = null
    }
    setMode('off')
  }, [])

  const startVideoFallback = useCallback(async (): Promise<boolean> => {
    try {
      if (videoRef.current && !videoRef.current.paused) {
        setMode('video')
        return true
      }
      const canvas = document.createElement('canvas')
      canvas.width = 16
      canvas.height = 16
      const ctx = canvas.getContext('2d')
      if (!ctx || typeof canvas.captureStream !== 'function') {
        return false
      }

      let tick = false
      const draw = () => {
        tick = !tick
        ctx.fillStyle = tick ? '#010101' : '#020202'
        ctx.fillRect(0, 0, 16, 16)
      }
      draw()

      const stream = canvas.captureStream(1)
      streamRef.current = stream

      const video = document.createElement('video')
      video.muted = true
      video.playsInline = true
      video.loop = true
      video.setAttribute('playsinline', '')
      video.setAttribute('muted', '')
      video.style.position = 'fixed'
      video.style.width = '1px'
      video.style.height = '1px'
      video.style.opacity = '0.001'
      video.style.pointerEvents = 'none'
      video.style.bottom = '0'
      video.style.right = '0'
      video.srcObject = stream
      document.body.appendChild(video)
      videoRef.current = video

      await video.play()
      canvasTimerRef.current = window.setInterval(draw, 1000)
      setMode('video')
      return true
    } catch {
      await releaseAll()
      return false
    }
  }, [releaseAll])

  const acquire = useCallback(async () => {
    if (document.visibilityState !== 'visible') return

    // 1. Try native Screen Wake Lock API (HTTPS / localhost)
    const nav = navigator as Navigator & {
      wakeLock?: { request: (type: 'screen') => Promise<WakeLockSentinelLike> }
    }
    if (nav.wakeLock && typeof nav.wakeLock.request === 'function') {
      try {
        if (sentinelRef.current && !sentinelRef.current.released) {
          setMode('native')
          return
        }
        const sentinel = await nav.wakeLock.request('screen')
        sentinelRef.current = sentinel
        sentinel.addEventListener?.('release', () => {
          sentinelRef.current = null
        })
        setMode('native')
        return
      } catch {
        // Fall through to LAN HTTP video fallback
      }
    }

    // 2. Fallback for plain HTTP LAN (e.g. http://192.168.1.50:8000)
    await startVideoFallback()
  }, [startVideoFallback])

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, enabled ? '1' : '0')
    } catch {
      // ignore
    }

    if (!enabled) {
      void releaseAll()
      return
    }

    void acquire()

    const onVisibility = () => {
      if (document.visibilityState === 'visible') {
        void acquire()
      }
    }
    // Re-arm on first user gesture if browser blocked initial autoplay before click/tap
    const onGesture = () => {
      if (!sentinelRef.current && (!videoRef.current || videoRef.current.paused)) {
        void acquire()
      }
    }

    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('pointerdown', onGesture, { passive: true })
    window.addEventListener('keydown', onGesture, { passive: true })

    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      window.removeEventListener('pointerdown', onGesture)
      window.removeEventListener('keydown', onGesture)
      void releaseAll()
    }
  }, [enabled, acquire, releaseAll])

  const toggle = useCallback(() => {
    setEnabled((v) => !v)
  }, [])

  return {
    enabled,
    active: mode !== 'off',
    mode,
    toggle,
  }
}
