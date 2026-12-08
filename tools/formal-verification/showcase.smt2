; Bounded routing and transport decision. No hosts, packets, addresses or network calls.
; Modes: Demo, Live, Showcase. Routes: registered demo, unknown demo,
; authorized-format live, reserved demo ID on live-shaped URL, invalid.
(declare-const mode Int)
(declare-const link Int)
(declare-const alias Bool)
(declare-const approved Bool)
(declare-const redis-ready Bool)
(declare-const on-cooldown Bool)
(declare-const address-allowed Bool)
(declare-const fault Int)
(declare-const provider Int)
(declare-const transport Bool)
(declare-const origin Int)
(declare-const new-car Bool)
(declare-const prior-cars-kept Bool)
(declare-const cooldown-unchanged Bool)
(declare-const identity Int)
(assert (! (and (<= 0 mode 2) (<= 0 link 4) (<= 0 fault 4)
                (=> alias (= link 0))) :named routing_input))
; Provider and origin: 0 none, 1 local fixture, 2 live. Identity abstracts
; canonicalization of one registered pair of URLs and one ordinary live listing.
(define-fun implementation () Bool
  (and (= provider (ite (and (= link 0) (not (= mode 1))) 1
                      (ite (and (not (= mode 0)) approved
                                (or (= link 2) (and (= fault 1) (= link 1)))) 2 0)))
       (= transport (and (= provider 2) (or redis-ready (= fault 2))
                         (or (not on-cooldown) (= fault 3))
                         (or address-allowed (= fault 4))))
       (= new-car (or (= provider 1) transport))
       (= origin (ite new-car provider 0))
       (= identity (ite (= provider 1) 1 (ite (= provider 2) 2 0)))
       prior-cars-kept
       (= cooldown-unchanged (not transport))))
(define-fun S01 () Bool (=> (= link 0) (not transport)))
(define-fun S02 () Bool (=> (= link 1) (= provider 0)))
(define-fun S03 () Bool (=> (= mode 0) (not transport)))
(define-fun S04 () Bool (=> (and (= mode 1) (= link 0)) (not new-car)))
(define-fun S05 () Bool (=> (and (= mode 2) new-car) (= origin (ite (= link 0) 1 2))))
(define-fun S06 () Bool (=> (not redis-ready) (not transport)))
(define-fun S07 () Bool (=> (and (not redis-ready) (not (= mode 1)) (= link 0)) new-car))
(define-fun S08 () Bool (=> (and (= provider 1) on-cooldown) cooldown-unchanged))
(define-fun S09 () Bool (=> (not new-car) prior-cars-kept))
(define-fun S10 () Bool (=> (= link 3) (= provider 0)))
(define-fun S11 () Bool (=> (and (= link 0) (not (= mode 1))) (= identity 1)))
(define-fun S12 () Bool (=> on-cooldown (not transport)))
(define-fun S13 () Bool (=> (not address-allowed) (not transport)))
