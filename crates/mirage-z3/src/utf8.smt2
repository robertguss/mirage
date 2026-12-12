(define-fun mirage_utf8 ((s String)) Bool
  (let ((tail (re.range "\u{80}" "\u{bf}")))
    (str.in_re s (re.* (re.union
      (re.range "\u{0}" "\u{7f}")
      (re.++ (re.range "\u{c2}" "\u{df}") tail)
      (re.++ (str.to_re "\u{e0}") (re.range "\u{a0}" "\u{bf}") tail)
      (re.++ (re.range "\u{e1}" "\u{ec}") tail tail)
      (re.++ (str.to_re "\u{ed}") (re.range "\u{80}" "\u{9f}") tail)
      (re.++ (re.range "\u{ee}" "\u{ef}") tail tail)
      (re.++ (str.to_re "\u{f0}") (re.range "\u{90}" "\u{bf}") tail tail)
      (re.++ (re.range "\u{f1}" "\u{f3}") tail tail tail)
      (re.++ (str.to_re "\u{f4}") (re.range "\u{80}" "\u{8f}") tail tail))))))
