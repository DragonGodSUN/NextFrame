import { useState, useEffect, useRef } from 'react';

export function useSessionStats() {
  const [startTime] = useState(() => Date.now());
  const [initialLength] = useState(() => 0);
  const [elapsed, setElapsed] = useState(0);
  const intervalRef = useRef<ReturnType<typeof setInterval>>();

  useEffect(() => {
    intervalRef.current = setInterval(() => {
      setElapsed(Math.floor((Date.now() - startTime) / 1000));
    }, 1000);
    return () => clearInterval(intervalRef.current);
  }, [startTime]);

  const formatTime = (sec: number) => {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    if (h > 0) return `${h}h ${m}m`;
    return `${m}m`;
  };

  return {
    elapsed,
    elapsedStr: formatTime(elapsed),
    startTime,
  };
}
