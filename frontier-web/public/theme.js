// 첫 화면이 그려지기 전에 저장된 화면 모드를 적용한다(깜빡임 방지). 기본은 어두운 모드. CSP 때문에 인라인이 아닌 별도 파일이다.
try {
  if (localStorage.getItem('theme') === 'light') document.documentElement.dataset.theme = 'light'
} catch { /* 저장소를 못 쓰면 기본값 */ }
