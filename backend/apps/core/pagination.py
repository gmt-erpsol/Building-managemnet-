from rest_framework.pagination import PageNumberPagination


class FlexPagination(PageNumberPagination):
    """Same as the default (50 per page) but a client may ask for bigger pages with ?page_size=N (up to 500): list screens that load the whole list
    make 1 request instead of one per 50 rows."""
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 500
