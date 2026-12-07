package ru.dedmos.dromprofit.data.next.api

import ru.dedmos.dromprofit.data.next.NextJson
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.ConfirmationPlan
import ru.dedmos.dromprofit.domain.next.RecordData

// Existing screen and Room representations are adapted only after typed HTTP decoding.
internal fun CarDetailDto.toDomain(): CarDetail = NextJson.car(NextJson.record(ApiJson.encode(this)))
internal fun LossItemDto.toDomain(): RecordData = RecordData(NextJson.record(ApiJson.encode(this)))
internal fun FieldErrorDto.toDomain(): RecordData = RecordData(NextJson.record(ApiJson.encode(this)))
internal fun ConfirmationDto.toDomain(): ConfirmationPlan =
    ConfirmationPlan(revision, items.map { it.toDomain() }, before_total, after_total, confirmation_token, expires_at)
