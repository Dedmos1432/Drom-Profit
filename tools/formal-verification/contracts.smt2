; Bounded: two commands use one modeled key across two session identities.
; Replay match presumes a previous committed success. No TTL/lease/DB model.
(declare-const same-owner Bool)
(declare-const same-key Bool)
(declare-const same-command Bool)
(declare-const owner-of-car Bool)
(declare-const current-revision Bool)
(declare-const valid-token Bool)
(declare-const plan-needed Bool)
(declare-const result Int)
(define-fun replay-visible () Bool (and same-owner same-key))
(define-fun implementation () Bool (= result
    (ite replay-visible (ite same-command 1 2)
      (ite (not owner-of-car) 3
        (ite (not current-revision) 4 (ite (and plan-needed (not valid-token)) 5 6))))))
; 1 replay, 2 key conflict, 3 not found, 4 revision conflict, 5 plan required, 6 apply
(define-fun R01 () Bool (=> (and same-owner same-key same-command) (= result 1)))
(define-fun R02 () Bool (=> (and same-owner same-key (not same-command)) (= result 2)))
(define-fun R03 () Bool (=> (not same-owner) (not (or (= result 1) (= result 2)))))
(define-fun R04 () Bool (=> (and (not replay-visible) owner-of-car (not current-revision)) (= result 4)))
(define-fun R05 () Bool (=> (and (not replay-visible) owner-of-car current-revision plan-needed (not valid-token)) (= result 5)))
