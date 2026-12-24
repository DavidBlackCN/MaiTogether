"""Only injected into isolated copies: seed states, suspend external background work.

The upstream read API, life engine, wake logic and hooks remain unmodified.
"""
import asyncio
from contextlib import suppress
from datetime import timedelta
from maibot_sdk import API


class AcceptanceProbe:
    async def on_load(self):
        await self._upstream_load()
        self.worker.cancel()
        with suppress(asyncio.CancelledError): await self.worker
        await self.acceptance_state()

    @API('acceptance_state', public=False, version='1')
    async def acceptance_state(self, kind='leisure', age=0, awake=False, all_day=False, nap_quiet=True, **kwargs):
        from .core.models import PlanInput
        now=self.now()
        self.config.life.schedule_enabled=not all_day
        self.config.life.nap_quiet=nap_quiet
        if not nap_quiet:
            # Keep this nap outside night hours at any test start time.
            self.config.life.sleep_hour = (now.hour + 2) % 24
            self.config.life.wake_hour = (now.hour + 3) % 24
        with self.store.db:
            for row in self.store.all('plan'): self.store.delete('plan',row['id'])
            self.store.delete('runtime','awakening')
            state=self.engine.state()
            self.store.put('state',{**state,'updated_at':(now-timedelta(seconds=age)).isoformat()})
        if kind:
            self.engine.create_plan(PlanInput(title='isolated fixture',kind=kind,location='home',
                start=now.isoformat(),end=(now+timedelta(minutes=10)).isoformat()),'',now,autonomous=True)
        if awake:
            with self.store.db:
                self.store.put('runtime',{'id':'awakening','until':(now+timedelta(seconds=60)).isoformat(),
                    'sleep_end':(now+timedelta(minutes=10)).isoformat(),'sleep_location':'home','session_id':'','user_id':''})
        return {'status': await self.get_life_status(), 'internal_sleeping': self.living.sleeping(now)}

    @API('acceptance_expire_wake', public=False, version='1')
    async def acceptance_expire_wake(self):
        now = self.now()
        wake = self.store.get('runtime', 'awakening')
        with self.store.db:
            self.store.put('runtime', {**wake, 'until': (now-timedelta(seconds=1)).isoformat()})
        before = list(self.store.db.iterdump())
        status = await self.get_life_status()
        behavior = await self.evaluate_behavior('proactive')
        return {'status': status, 'behavior': behavior, 'internal_sleeping': self.living.sleeping(now),
                'read_only': before == list(self.store.db.iterdump())}

    @API('acceptance_farewell', public=False, version='1')
    async def acceptance_farewell(self, stream_id):
        assert self.living.wake_for_message('晚安，去睡吧', stream_id, self.now(), '10001')
        return [await self.sleep_before_send({'session_id': stream})
                for stream in (stream_id, 'another-session')]

    @API('acceptance_person', public=False, version='1')
    async def acceptance_person(self, stream_id, user_id='10001'):
        await self.identify_person(stream_id,user_id,'qq')
        p=self.anniversaries.save_profile('fixture',stream_id,user_id=user_id)
        with self.store.db: self.store.put('profile',{**p,'intimacy':3,'intimacy_mode':'manual'})
        return True

    @API('acceptance_chat_images', public=False, version='1')
    async def acceptance_chat_images(self, enabled):
        self.config.diary.chat_images_enabled = enabled
        self.config.diary.image_service_enabled = enabled
        return True

    @API('acceptance_selfie_details', public=False, version='1')
    async def acceptance_selfie_details(self):
        return [event['details'] for event in self.store.all('experience')
                if '应邀准备自拍' in event['summary']]

    @API('acceptance_delayed_image', public=False, version='1')
    async def acceptance_delayed_image(self, stream_id, release=False, fail=False):
        """Pause only generation. Run upstream show_life, job, delivery and failure notice."""
        from contextlib import ExitStack
        from unittest.mock import AsyncMock, patch
        from .integrations import life_images as module
        life = self.life_images
        if release:
            self._image_gate.set()
            try:
                await asyncio.wait_for(self._image_finished.wait(), 5)
                return self._image_status
            finally:
                self._image_fixture.close()
        self._image_gate = asyncio.Event()
        self._image_finished = asyncio.Event()
        self._image_status = 'pending'
        event = life.selfie_subject(stream_id, self.now())
        life.group_photo_requests.pop(stream_id, None)
        stack = self._image_fixture = ExitStack()
        send = module.send_details

        async def observe(*args, **kwargs):
            result = await send(*args, **kwargs)
            self._image_status = 'sent' if result.get('sent') else 'blocked'
            if self._image_status == 'sent' or not kwargs.get('image'):
                self._image_finished.set()
            return result

        async def illustrate(*args):
            await self._image_gate.wait()
            if fail:
                raise ValueError("fixture generation failure")
            return {"image_prompt": "isolated fixture"}
        async def quiet(*args):
            await asyncio.Event().wait()

        stack.enter_context(patch.object(life, 'short_wait', .03))
        stack.enter_context(patch.object(life, 'acknowledge', quiet))
        stack.enter_context(patch.object(life.images, 'illustrate', illustrate))
        stack.enter_context(patch.object(life.images, 'original_base64', return_value=
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC'))
        stack.enter_context(patch.object(module, 'send_details', observe))
        stack.enter_context(patch.object(module, 'failure_reply', AsyncMock(return_value="fixture failure notice")))
        stack.enter_context(patch.object(self.config.diary, 'chat_images_enabled', True))
        stack.enter_context(patch.object(self.config.diary, 'image_service_enabled', True))
        return event['id']

    @API('acceptance_delivery', public=False, version='1')
    async def acceptance_delivery(self, mode='space', stream_id='', suffix='one'):
        try:
            if mode == 'image':
                pixel = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC'
                return await self.ctx.send.image(pixel, stream_id, return_details=True,
                    storage_message=True, sync_to_maisaka_history=True)
            if mode == 'message':
                return await self.ctx.send.text('isolated life sharing', stream_id,
                    return_details=True, storage_message=True, sync_to_maisaka_history=True)
            day = 'fixture-' + suffix
            self.config.diary.publish_mode = '手动发布'
            pub = self.diary_publisher
            if not self.store.find('diary_publication', day):
                pub.put({'id': day, 'day': day, 'status': '草稿', 'content': 'isolated public diary'})
            await pub.publish(day, self.now())
            return self.store.get('diary_publication', day)
        except Exception as error:
            return {'status': self.store.get('diary_publication', day)['status'] if mode == 'space' else '', 'error': str(error)}

    @API('acceptance_share', public=False, version='1')
    async def acceptance_share(self, stream_id):
        from .core.models import ExperienceInput
        now = self.now()
        cfg = self.config.proactive
        cfg.enabled, cfg.mode, cfg.session_ids = True, '主动表达', [stream_id]
        cfg.start_hour = cfg.end_hour = 0
        cfg.daily_limit, cfg.cooldown_minutes = 10, 1
        self.engine.record_experience(ExperienceInput(summary='isolated reading', importance=8,
            occurred_at=now.isoformat(), source='simulated', evidence='fixture'), stream_id, now)
        try:
            await self.living.share(now)
        except RuntimeError:
            pass
        finally:
            cfg.enabled = False
        return self.store.all('share_receipt')
