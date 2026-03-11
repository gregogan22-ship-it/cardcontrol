import gradio as gr
import pandas as pd
import plotly.express as px
from supabase import create_client, Client
import os
from datetime import datetime, timedelta
import threading
import time
import json
from queue import Queue
import plotly.graph_objects as go

# ==================== КОНФИГУРАЦИЯ ====================
# Замените на свои значения из Supabase (или используйте переменные окружения)
SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://veedumhehphbbfbcodhy.supabase.co")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InZlZWR1bWhlaHBoYmJmYmNvZGh5Iiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc3Mjg2NDY1OSwiZXhwIjoyMDg4NDQwNjU5fQ.TOrRKWZfPk-Ouy77bbMOfa9zrxQLjNMZiZlQrr-7gxU")

# Названия таблиц и колонок (ЗАМЕНИТЕ НА СВОИ!)
TABLE_NAME = "questionnaires"  # ваша таблица с анкетами
DATE_COLUMN = "created_at"      # колонка с датой/временем
SHOP_COLUMN = "coffee_shop_address"  # колонка с адресом кофейни

# ==================== ПОДКЛЮЧЕНИЕ К SUPABASE ====================
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# Очередь для уведомлений о новых записях (для потокобезопасности)
update_queue = Queue()

# ==================== ФУНКЦИИ ДЛЯ РАБОТЫ С ДАННЫМИ ====================

def get_daily_stats(days_back=30):
    """
    Получает статистику по дням и кофейням за последние N дней
    """
    try:
        # Рассчитываем дату, с которой начинаем показывать данные
        start_date = (datetime.now() - timedelta(days=days_back)).isoformat()
        
        # Запрашиваем данные из Supabase
        response = supabase.table(TABLE_NAME) \
            .select(f"{DATE_COLUMN}, {SHOP_COLUMN}") \
            .gte(DATE_COLUMN, start_date) \
            .order(DATE_COLUMN, desc=True) \
            .execute()
        
        if not response.data:
            # Если данных нет, возвращаем пустой DataFrame
            return pd.DataFrame(columns=['date', 'coffee_shop', 'count'])
        
        # Преобразуем в DataFrame
        df = pd.DataFrame(response.data)
        
        # Переименовываем колонки для удобства
        df = df.rename(columns={
            DATE_COLUMN: 'date', 
            SHOP_COLUMN: 'coffee_shop'
        })
        
        # Преобразуем дату в формат datetime и извлекаем только дату (без времени)
        df['date'] = pd.to_datetime(df['date']).dt.date
        
        # Группируем по дате и кофейне
        stats = df.groupby(['date', 'coffee_shop']).size().reset_index(name='count')
        
        # Сортируем по дате (сначала новые)
        stats = stats.sort_values('date', ascending=False)
        
        return stats
    
    except Exception as e:
        print(f"Ошибка при получении данных: {e}")
        return pd.DataFrame(columns=['date', 'coffee_shop', 'count'])

def get_summary_stats():
    """
    Получает суммарную статистику для карточек вверху дашборда
    """
    try:
        # Общее количество выданных карт
        total_response = supabase.table(TABLE_NAME).select("*", count="exact").execute()
        total_cards = total_response.count if hasattr(total_response, 'count') else len(total_response.data)
        
        # Количество кофеен
        shops_response = supabase.table(TABLE_NAME) \
            .select(SHOP_COLUMN) \
            .execute()
        
        df_shops = pd.DataFrame(shops_response.data)
        unique_shops = df_shops[SHOP_COLUMN].nunique() if not df_shops.empty else 0
        
        # Выдачи за сегодня
        today_start = datetime.now().date().isoformat()
        today_response = supabase.table(TABLE_NAME) \
            .select("*", count="exact") \
            .gte(DATE_COLUMN, today_start) \
            .execute()
        
        today_cards = today_response.count if hasattr(today_response, 'count') else len(today_response.data)
        
        return {
            'total': total_cards,
            'shops': unique_shops,
            'today': today_cards
        }
    
    except Exception as e:
        print(f"Ошибка при получении сводной статистики: {e}")
        return {'total': 0, 'shops': 0, 'today': 0}

def create_timeline_chart(stats_df):
    """
    Создает график динамики выдач по дням
    """
    if stats_df.empty:
        # Возвращаем пустой график с сообщением
        fig = go.Figure()
        fig.add_annotation(
            text="Нет данных для отображения",
            xref="paper", yref="paper",
            x=0.5, y=0.5, showarrow=False
        )
        fig.update_layout(
            title="Динамика выдач по дням",
            xaxis_title="Дата",
            yaxis_title="Количество карт"
        )
        return fig
    
    # Группируем по дате для общего графика
    daily_total = stats_df.groupby('date')['count'].sum().reset_index()
    
    # Создаем линейный график
    fig = px.line(
        daily_total, 
        x='date', 
        y='count',
        title="Динамика выдач по дням",
        labels={'date': 'Дата', 'count': 'Количество карт', 'coffee_shop': 'Кофейня'}
    )
    
    # Добавляем точки на линии
    fig.update_traces(mode='lines+markers', marker=dict(size=8))
    
    # Настраиваем внешний вид
    fig.update_layout(
        xaxis_title="Дата",
        yaxis_title="Количество выданных карт",
        hovermode='x unified',
        template='plotly_white'
    )
    
    return fig

def create_shop_comparison_chart(stats_df):
    """
    Создает столбчатую диаграмму сравнения кофеен
    """
    if stats_df.empty:
        fig = go.Figure()
        fig.add_annotation(
            text="Нет данных для отображения",
            xref="paper", yref="paper",
            x=0.5, y=0.5, showarrow=False
        )
        fig.update_layout(title="Сравнение кофеен")
        return fig
    
    # Суммируем по кофейням
    shop_totals = stats_df.groupby('coffee_shop')['count'].sum().reset_index()
    shop_totals = shop_totals.sort_values('count', ascending=True)
    
    # Создаем горизонтальную столбчатую диаграмму
    fig = px.bar(
        shop_totals,
        x='count',
        y='coffee_shop',
        orientation='h',
        title="Всего выдано карт по кофейням",
        labels={'count': 'Количество карт', 'coffee_shop': 'Кофейня'},
        color='count',
        color_continuous_scale='Viridis'
    )
    
    fig.update_layout(
        yaxis_title="Кофейня",
        xaxis_title="Количество выданных карт",
        template='plotly_white'
    )
    
    return fig

def get_last_update_time():
    """Возвращает время последнего обновления данных"""
    return datetime.now().strftime("%d.%m.%Y %H:%M:%S")

# ==================== ФУНКЦИЯ ПОДПИСКИ НА ИЗМЕНЕНИЯ ====================

def subscribe_to_changes():
    """
    Подписывается на INSERT события в таблице и отправляет уведомления в очередь
    Запускается в отдельном потоке
    """
    def handle_insert(payload):
        print(f"🔔 Новая запись! ID: {payload.get('id', 'unknown')}")
        # Кладем уведомление в очередь
        update_queue.put(datetime.now())
    
    try:
        print("🔄 Подключаюсь к Realtime каналу...")
        channel = supabase.channel("db-changes")
        
        # Подписываемся на INSERT события в нашей таблице
        channel.on_postgres_changes(
            event="INSERT",
            schema="public",
            table=TABLE_NAME,
            callback=handle_insert
        )
        
        channel.subscribe()
        print("✅ Realtime подключение установлено. Ожидание новых записей...")
        
        # Держим поток живым
        while True:
            time.sleep(1)
            
    except Exception as e:
        print(f"❌ Ошибка в Realtime подключении: {e}")
        print("🔄 Переподключение через 5 секунд...")
        time.sleep(5)
        subscribe_to_changes()

# ==================== GRADIO ИНТЕРФЕЙС ====================

# Создаем интерфейс с блоками для лучшей организации
with gr.Blocks(title="📊 Дашборд выдачи карт лояльности", theme=gr.themes.Soft()) as dashboard:
    
    gr.Markdown("""
    # ☕ Дашборд выдачи карт лояльности
    ### Автоматическое обновление при добавлении новых анкет
    """)
    
    # Статусная строка
    with gr.Row():
        status_text = gr.Markdown(f"🟢 **Статус:** Данные загружены. Последнее обновление: {get_last_update_time()}")
    
    # Карточки с ключевыми показателями
    with gr.Row():
        with gr.Column(scale=1, min_width=150):
            total_cards = gr.Number(label="💰 Всего выдано карт", value=0)
        with gr.Column(scale=1, min_width=150):
            today_cards = gr.Number(label="📅 Выдано сегодня", value=0)
        with gr.Column(scale=1, min_width=150):
            shops_count = gr.Number(label="🏪 Кофеен", value=0)
    
    # Таблица с детальным отчетом
    gr.Markdown("### 📋 Детальный отчет по дням и кофейням")
    report_table = gr.Dataframe(
        headers=["Дата", "Кофейня", "Количество"],
        label="",
        interactive=False,
        wrap=True
    )
    
    # Графики
    with gr.Row():
        with gr.Column(scale=1):
            timeline_chart = gr.Plot(label="Динамика выдач")
        with gr.Column(scale=1):
            shop_chart = gr.Plot(label="Сравнение кофеен")
    
    # Кнопка ручного обновления и статус
    with gr.Row():
        refresh_btn = gr.Button("🔄 Обновить вручную", variant="primary", size="sm")
        auto_update_check = gr.Checkbox(label="Автообновление (каждые 30 сек)", value=True)
    
    # Скрытое текстовое поле для хранения состояния автообновления
    last_update = gr.State(value=datetime.now())
    
    # ==================== ФУНКЦИИ ДЛЯ ОБНОВЛЕНИЯ ИНТЕРФЕЙСА ====================
    
    def refresh_dashboard():
        """Обновляет все данные на дашборде"""
        print("📊 Обновление дашборда...")
        
        # Получаем статистику за последние 30 дней
        stats = get_daily_stats(days_back=30)
        
        # Получаем сводную статистику
        summary = get_summary_stats()
        
        # Создаем графики
        timeline = create_timeline_chart(stats)
        comparison = create_shop_comparison_chart(stats)
        
        # Форматируем таблицу для отображения
        if not stats.empty:
            display_table = stats.copy()
            display_table['date'] = pd.to_datetime(display_table['date']).dt.strftime('%d.%m.%Y')
        else:
            display_table = pd.DataFrame(columns=["Дата", "Кофейня", "Количество"])
        
        update_time = get_last_update_time()
        status = f"🟢 **Статус:** Данные загружены. Последнее обновление: {update_time}"
        
        return (
            status,
            summary['total'],
            summary['today'],
            summary['shops'],
            display_table,
            timeline,
            comparison,
            datetime.now()
        )
    
    def check_for_updates(current_time):
        """Проверяет, были ли новые записи с момента последнего обновления"""
        # Проверяем, есть ли что-то в очереди
        if not update_queue.empty():
            # Очищаем очередь
            while not update_queue.empty():
                update_queue.get()
            print("🔄 Обнаружены новые данные! Обновляем...")
            # Возвращаем True, чтобы инициировать обновление
            return refresh_dashboard()
        
        # Если ничего нет, возвращаем текущие значения без изменений
        return (
            status_text.value,
            total_cards.value,
            today_cards.value,
            shops_count.value,
            report_table.value,
            timeline_chart.value,
            shop_chart.value,
            current_time
        )
    
    # ==================== ПОДКЛЮЧАЕМ СОБЫТИЯ ====================
    
    # Обновление по кнопке
    refresh_btn.click(
        fn=refresh_dashboard,
        inputs=[],
        outputs=[status_text, total_cards, today_cards, shops_count, report_table, timeline_chart, shop_chart, last_update]
    )
    
    # Автоматическое обновление по таймеру (каждые 30 секунд)
    # и при получении уведомления из очереди
    dashboard.load(
        fn=check_for_updates,
        inputs=[last_update],
        outputs=[status_text, total_cards, today_cards, shops_count, report_table, timeline_chart, shop_chart, last_update],
        every=30  # Проверяем каждые 30 секунд
    )
    
    gr.Markdown("""
    ---
    ### ℹ️ Как это работает
    * Дашборд автоматически обновляется при появлении новых записей в базе данных
    * Можно также обновить вручную кнопкой выше
    * Данные показываются за последние 30 дней
    * Для работы требуется активное подключение к Supabase
    """)

# ==================== ЗАПУСК ПРИЛОЖЕНИЯ ====================

if __name__ == "__main__":
    print("="*50)
    print("🚀 Запуск дашборда выдачи карт лояльности")
    print("="*50)
    
    # Запускаем поток для прослушивания изменений в Supabase
    realtime_thread = threading.Thread(target=subscribe_to_changes, daemon=True)
    realtime_thread.start()
    
    # Запускаем Gradio приложение
    print("🌐 Веб-интерфейс доступен по адресу: http://localhost:7860")
    print("📱 Для доступа с других устройств используйте локальный IP")
    print("="*50)
    
    dashboard.launch(
        server_name="0.0.0.0",  # Слушаем все интерфейсы
        server_port=7860,        # Порт по умолчанию для Gradio
        share=False              # Сделайте True для временного публичного URL
    )