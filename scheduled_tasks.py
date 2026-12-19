from vercel.schedules import ScheduleMetadata, schedule

from api.weekly import weekly


@schedule(cron="0 7 * * 1", timezone="Asia/Jakarta", name="laporan-mingguan")
async def laporan_mingguan(metadata: ScheduleMetadata) -> None:
    await weekly()
